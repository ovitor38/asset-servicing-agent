# Arquitetura do Sistema — Asset Servicing Agent

## Visão Geral

O **Asset Servicing Agent** é uma API que automatiza a leitura de avisos de eventos corporativos em PDF (dividendos, JCP, bonificações, grupamentos, etc.) e produz registros estruturados, validados e auditáveis para operações de custódia, cálculo de provento, conciliação e base regulatória.

O sistema combina dois padrões arquiteturais:

- **Pipeline** como espinha dorsal — garante ordem explícita, rastreabilidade por estágio e facilidade de debug.
- **Hexagonal (Ports & Adapters)** nas bordas — isola o domínio de qualquer infraestrutura (LLM, banco, PDF), permitindo trocar provedores sem alterar regras de negócio.

A validação acontece dentro de um **agente com tool-calling**: o modelo de linguagem recebe todas as ferramentas de validação no contexto e decide autonomamente quando e quais chamar. Os **vereditos das validações, porém, são computados por código Python determinístico** — o modelo decide *quando* validar, mas nunca *o que* é válido.

---

## Fluxo Principal

```
┌──────────┐     ┌───────────────────────────────────────────────────────┐
│  Cliente │───▶│                     FastAPI (HTTP)                     |
│ (curl /  │     └───────────────────┬───────────────────────────────────┘
│  Swagger)│                         │
└──────────┘                         ▼
                         ┌───────────────────────┐
                         │   Pipeline Processor  │  ← orquestrador
                         └───────────┬───────────┘
                                     │
              ┌──────────────────────┼──────────────────────────┐
              │                      │                          │
              ▼                      ▼                          ▼
     ┌────────────────┐   ┌─────────────────────┐   ┌──────────────────┐
     │  1. Ingestão   │   │  2. Extração        │   │  3. Confiança    │
     │  PDF → imagens │   │  Agente + Tools     │   │  Score híbrido   │
     └────────┬───────┘   └──────────┬──────────┘   └─────────┬────────┘
              │                      │                        │
              └──────────────────────┴────────────────────────┘
                                     │
              ┌──────────────────────┼──────────────────────────┐
              │                                                 │
              ▼                                                 ▼
     ┌────────────────┐                                ┌─────────────────────┐
     │  4. Roteamento │                                │  5. Serialização    │
     │  Revisão humana│                                │  JSON               │
     └────────┬───────┘                                └─────────────────────┘
              │
              ▼
     ┌────────────────┐
     │   PostgreSQL   │
     │  (persistência)│
     └────────────────┘
```

---

## Camadas da Arquitetura

### 1. Domain (Núcleo)

**Localização:** `app/domain/`

É a camada mais interna da arquitetura hexagonal. Não depende de nenhuma biblioteca externa — apenas Python puro. Contém as regras de negócio e os contratos que o resto do sistema deve respeitar.

#### `entities.py` — Entidades de Domínio

| Entidade | Responsabilidade |
|---|---|
| `ExtractedField` | Representa um único campo extraído do PDF, carregando valor, confiança (0–1), evidência textual, número de página e flags de revisão. Calcula automaticamente o nível de confiança (HIGH/MEDIUM/LOW). |
| `CorporateEventRecord` | O registro completo de um evento corporativo. Agrega todos os campos extraídos, resultados de validação, match no golden, trace do agente e metadados de revisão. |
| `ValidationResult` | Resultado de uma validação específica: nome do check, se passou, detalhe, esperado vs. encontrado. |
| `GoldenRecord` | Representação de uma linha do `golden_records.csv`. |
| `EventType` | Enum dos tipos de evento reconhecidos: DIVIDENDO, JCP, BONIFICACAO, GRUPAMENTO, DESDOBRAMENTO, SUBSCRICAO, AMORTIZACAO, DESCONHECIDO. |
| `ConfidenceLevel` | Enum HIGH / MEDIUM / LOW calculado a partir do score numérico. |
| `ReviewStatus` | Estado da revisão humana: PENDING / RESOLVED / AUTO_APPROVED. |

**Método central de `CorporateEventRecord.compute_overall_confidence()`:**
Calcula a média dos scores dos campos presentes. Se qualquer validação falhou ou há campos com confiança < 0,5, marca o registro para revisão humana.

#### `ports.py` — Interfaces (Inversão de Dependência)

Define os contratos que as implementações externas devem seguir. O domínio nunca importa um adapter diretamente — apenas os ports.

| Port | Contrato |
|---|---|
| `PDFRendererPort` | `render_pages(pdf_path) → list[bytes]` — converte PDF em lista de imagens PNG |
| `LLMPort` | `complete(messages, tools, response_format) → dict` — chamada ao modelo de linguagem |
| `GoldenRepoPort` | `find_by_isin / find_by_ticker / find_by_cnpj / find_by_name / all_records` — acesso à base de referência |
| `RegistroRepoPort` | `save / get / list_all / list_pending_review / update_review_status` — persistência dos registros |

---

### 2. Adapters (Implementações das Interfaces)

**Localização:** `app/adapters/`

Cada adapter implementa um port e encapsula uma tecnologia específica. Trocar de tecnologia = criar um novo adapter, sem tocar no domínio.

#### `pdf_pymupdf.py` — Renderizador de PDF

Usa **PyMuPDF (fitz)** para renderizar cada página do PDF como PNG a 150 DPI.

**Por que imagem em vez de texto?**
Os PDFs do lote usam fontes com CMap customizado (subset embedding). Extração de texto via pypdf retorna caracteres embaralhados. Renderizar como imagem resolve tanto PDFs nativos quanto escaneados pelo mesmo caminho, sem dependência de Poppler ou Tesseract.

```
PDF → fitz.open() → page.get_pixmap(150 DPI) → PNG bytes
```

#### `llm_litellm.py` — Cliente LLM Agnóstico

Usa **litellm** para normalizar a interface de tool-calling no padrão OpenAI entre três provedores:

| `LLM_PROVIDER` | `LLM_MODEL` (exemplo) | Chave necessária |
|---|---|---|
| `gemini` | `gemini/gemini-2.0-flash` | `GEMINI_API_KEY` |
| `openai` | `openai/gpt-4o` | `OPENAI_API_KEY` |
| `openrouter` | `openrouter/google/gemini-2.0-flash` | `OPENROUTER_API_KEY` |

Trocar de provedor: alterar duas variáveis no `.env`. Nenhum código muda.

Inclui **retry automático com backoff exponencial** (até 3 tentativas) via `tenacity`.

#### `golden_memory.py` — Base de Referência em Memória

Carrega `golden_records.csv` uma única vez na inicialização e mantém três índices em dicionários Python:

- `_by_isin` — lookup O(1) por ISIN (normalizado para maiúsculas)
- `_by_ticker` — lookup O(1) por ticker
- `_by_cnpj` — lookup O(1) por CNPJ (normalizado para apenas dígitos)

Para busca por nome do emissor, usa **rapidfuzz** (`token_sort_ratio`) com limiar de 85% de similaridade por padrão.

**Por que não banco vetorial?**
A base tem 12 registros. Embeddings adicionariam latência e imprecisão sem nenhum ganho real. Um banco vetorial faria sentido com milhares de emissores e necessidade de desambiguação semântica.

#### `repo_postgres.py` — Persistência PostgreSQL

Usa **SQLAlchemy async** com **asyncpg** para acesso não-bloqueante ao PostgreSQL.

Schema da tabela `registros`:

| Coluna | Tipo | Descrição |
|---|---|---|
| `id` | UUID | Chave primária gerada na aplicação |
| `document_id` | VARCHAR | Nome do arquivo sem extensão (índice) |
| `document_path` | TEXT | Caminho completo do PDF |
| `overall_confidence` | VARCHAR | Score numérico serializado |
| `needs_human_review` | VARCHAR | "true" / "false" |
| `review_status` | VARCHAR | PENDING / RESOLVED / AUTO_APPROVED |
| `review_note` | TEXT | Nota do operador na resolução |
| `payload` | JSONB | Registro completo serializado (schema flexível) |
| `created_at` | TIMESTAMPTZ | Criação |
| `updated_at` | TIMESTAMPTZ | Última atualização |

O `JSONB` permite que o schema do registro evolua sem migrações de banco, enquanto as colunas estruturadas permitem filtragem eficiente (ex.: listar apenas pendentes).

---

### 3. Agent (Orquestração Agentic)

**Localização:** `app/agent/`

É o coração da extração. Implementa o padrão **ReAct** (Raciocinar → Agir → Observar) via tool-calling nativo do modelo.

#### `tools.py` — Ferramentas de Validação

O modelo recebe **todas as 5 tools** no contexto inicial e decide autonomamente quando chamar cada uma, com base no que encontra no documento. Cada tool é:

1. Uma **função Python pura** — determinística, sem efeitos colaterais, 100% testável
2. Um **JSON schema** — descreve ao modelo o propósito, parâmetros e quando usar
3. Executada pelo **dispatcher** — que roteia a chamada do modelo para a função correta

| Tool | Quando o modelo a chama | O que faz |
|---|---|---|
| `buscar_no_golden` | Sempre que extrai ISIN, ticker, CNPJ ou nome do emissor | Lookup nos 4 índices do golden repo; retorna o registro ou "não encontrado" |
| `validar_isin` | Sempre que extrai um ISIN | Valida formato (regex) + dígito verificador Luhn mod-10 |
| `validar_coerencia_datas` | Quando extrai ≥ 2 datas | Verifica ordem cronológica (aprovação ≤ com ≤ ex ≤ pagamento) e campos obrigatórios por tipo de evento |
| `validar_valor_liquido_bruto` | Quando extrai valor bruto e líquido | Aplica regra tributária: JCP → líquido ≈ 85% do bruto (IRRF 15%); Dividendo → líquido = bruto |
| `classificar_tipo_evento` | Quando o tipo está ambíguo | Confronta indícios textuais com taxonomia de eventos via keyword scoring |

**Detalhe do `validar_isin` — Algoritmo Luhn:**
```
ISIN → cada letra substituída por seu valor numérico (A=10, B=11, ..., Z=35)
     → string de dígitos
     → Luhn mod-10 aplicado da direita para esquerda
     → soma total deve ser divisível por 10
```

**Nota sobre os ISINs do lote:** os ISINs do `golden_records.csv` são fictícios (declarado no enunciado) e não possuem dígito verificador válido. A tool os flagrará corretamente como inválidos, e os documentos serão roteados para revisão humana — comportamento esperado e auditável.

#### `orchestrator.py` — Loop de Tool-Calling

```
┌─────────────────────────────────────────────────┐
│              Loop (máx. MAX_TOOL_ROUNDS)        │
│                                                 │
│  1. Envia mensagens + todas as tools ao modelo  │
│  2. Modelo responde com conteúdo OU tool_calls  │
│     ├─ Se tool_calls: executa cada tool         │
│     │   ├─ Resultado appended ao histórico      │
│     │   └─ Entra no audit_trace                 │
│     └─ Se sem tool_calls: parse do JSON final   │
└─────────────────────────────────────────────────┘
```

**System prompt:** instrui o modelo sobre os campos a extrair, a taxonomia de eventos, o processo obrigatório e o schema JSON exato da saída. O modelo deve retornar apenas JSON puro (sem markdown).

**Audit trace:** cada round do loop (incluindo qual tool foi chamada, com quais argumentos e qual resultado retornou) é salvo no `agent_trace` do registro. O operador pode auditar o raciocínio do agente campo a campo.

**Imagens das páginas:** enviadas como `image_url` com dados base64 (padrão OpenAI, aceito pelos três provedores). Cada página é prefixada com `[Página N]` para o modelo referenciar a localização dos campos.

---

### 4. Pipeline (Estágios Sequenciais)

**Localização:** `app/pipeline/`

#### Estágio 1 — Ingestão (`ingestion.py`)

Valida que o arquivo existe e é PDF, depois delega ao `PDFRendererPort` para obter as imagens. Resultado: `list[bytes]` (PNG por página).

#### Estágio 2 — Extração (`extraction.py`)

Chama o orquestrador do agente e mapeia o JSON retornado para a entidade `CorporateEventRecord`. Normaliza:
- Datas para o formato `YYYY-MM-DD`
- Valores numéricos: `"1.234,56"` → `1234.56`
- Campos ausentes/nulos ficam como `None` (não como string vazia)

Se o agente retornar JSON inválido, o campo `_parse_error` é detectado e o documento vai direto para revisão humana com motivo documentado.

#### Estágio 3 — Confiança (`confidence.py`)

Aplica o **modelo híbrido de confiança**:

```
Confiança final do campo = confiança auto-reportada pelo LLM
                         − penalidade se validação falhou (−0,25)
                         (mínimo: 0,0)

Confiança geral = média dos campos presentes

Nível:
  HIGH   → geral ≥ threshold E sem validações falhas
  MEDIUM → geral ≥ 0,50 E no máximo 1 validação falha
  LOW    → demais casos
```

Campos penalizados têm `needs_review = True` e `review_reason` preenchido com o nome da validação que falhou.

#### Estágio 4 — Roteamento (`routing.py`)

Decisão binária determinística: o registro vai para revisão humana ou é auto-aprovado. Critérios de disparo (qualquer um é suficiente):

1. Confiança geral abaixo do limiar (`CONFIDENCE_THRESHOLD`, padrão 0,75)
2. Qualquer validação determinística com falha
3. Qualquer campo obrigatório ausente (`emissor`, `isin`, `tipo_evento`)
4. Qualquer campo individual com confiança < 0,50
5. Agente sinalizou `revisao_necessaria: true`

Todos os motivos são coletados e armazenados em `review_reasons` para rastreabilidade completa. Se nenhum critério for atingido, o registro recebe `ReviewStatus.AUTO_APPROVED`.

#### Estágio 5 — Serialização (`serialization.py`)

Gera um JSON por documento (`output/{document_id}.json`):
```json
{
  "document": "01_energetica_vale_tiete_dividendo",
  "path": "/tmp/01_energetica_vale_tiete_dividendo.pdf",
  "status": "APPROVED",
  "overall_confidence": { "value": 0.92, "level": "HIGH" },
  "fields": {
    "issuer": {
      "value": "Energética Vale do Tietê S.A.",
      "confidence": 0.95,
      "confidence_level": "HIGH",
      "evidence": "trecho exato do documento",
      "page": 1,
      "needs_review": false,
      "review_reason": null
    },
    "payment_date": null
  },
  "validations": [
    { "check": "validar_isin", "passed": false, "detail": "dígito verificador inválido", "expected": null, "found": null }
  ],
  "golden_match": {
    "found": true,
    "record": { "issuer": "...", "isin": "...", "ticker": "..." }
  },
  "human_review": {
    "required": true,
    "status": "PENDING",
    "reasons": ["Validação 'validar_isin' falhou: dígito verificador inválido"]
  },
  "traceability": {
    "tool_calls": [
      { "round": 1, "tool": "buscar_no_golden", "args": {...}, "result": {...} },
      { "round": 1, "tool": "validar_isin", "args": {...}, "result": {...} }
    ]
  }
}
```

---

### 5. API (FastAPI)

**Localização:** `app/api/`

#### Injeção de Dependências (`deps.py`)

Cada adapter é instanciado **uma única vez** via `@lru_cache` e injetado pelo sistema de DI do FastAPI. Para substituir um adapter em testes, basta fazer `app.dependency_overrides[get_llm] = lambda: FakeLLM()`.

#### Endpoints

**`POST /documents/`**
- Recebe um PDF via `multipart/form-data`
- Salva temporariamente em disco, roda o pipeline completo, apaga o temporário
- Retorna o `RecordOutputSchema` completo com todos os campos, validações e audit trail
- Status 201 em sucesso, 422 se não for PDF

**`GET /records/`**
- Lista todos os registros processados (paginação via `skip` e `limit`)

**`GET /records/{id}`**
- Retorna um registro específico pelo UUID
- Inclui audit trail completo das tool-calls
- 404 se não encontrado

**`GET /review/`**
- Lista apenas registros com `review_status = PENDING`
- É a "fila de trabalho" do operador de Asset Servicing

**`POST /review/{id}/resolve`**
- Body: `{ "status": "RESOLVED", "nota": "Confirmado manualmente" }`
- Atualiza o status da revisão no banco
- 404 se não encontrado

**`GET /health`**
- Health check simples, retorna `{ "status": "ok", "version": "0.1.0" }`

#### Schemas Pydantic (`schemas/record.py`)

Todos os endpoints têm schemas de entrada e saída tipados com **Pydantic v2**, que garante:
- Validação automática dos dados de entrada
- Documentação gerada automaticamente no Swagger (`/docs`)
- Serialização consistente da saída

---

### 6. Configuração (`config.py`)

Usa **pydantic-settings** para ler variáveis de ambiente (ou `.env`):

| Variável | Padrão | Descrição |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | Provedor: `gemini`, `openai`, `openrouter` |
| `LLM_MODEL` | `gemini/gemini-2.0-flash` | Modelo completo no formato litellm |
| `GEMINI_API_KEY` | — | Chave Gemini (obrigatória se provider=gemini) |
| `OPENAI_API_KEY` | — | Chave OpenAI |
| `OPENROUTER_API_KEY` | — | Chave OpenRouter |
| `DATABASE_URL` | `postgresql+asyncpg://...` | URL de conexão async com Postgres |
| `CONFIDENCE_THRESHOLD` | `0.75` | Limiar de confiança para aprovação automática |
| `MAX_TOOL_ROUNDS` | `6` | Máximo de rounds no loop do agente |
| `GOLDEN_RECORDS_PATH` | `../golden_records/golden records.csv` | Caminho do CSV de referência |
| `OUTPUT_DIR` | `./output` | Diretório dos JSONs gerados |

---

## Testes

**Localização:** `tests/`  
**Total:** 71 testes, 100% passando.

### Estratégia

O LLM **nunca é chamado nos testes**. A suíte é completamente determinística e gratuita.

- Para testes unitários: o domínio é testado diretamente, sem qualquer mock.
- Para testes de integração: `FakeLLM` retorna uma resposta pré-construída; `FakeRegistroRepo` usa dicionário em memória; `FakeRenderer` retorna bytes sintéticos.
- A troca de dependências usa `app.dependency_overrides` do FastAPI — o mesmo mecanismo de DI da produção.

### Organização

```
tests/
├── unit/
│   ├── domain/
│   │   └── test_entities.py        # CorporateEventRecord, ExtractedField, níveis de confiança
│   ├── tools/
│   │   ├── test_validar_isin.py    # Luhn, formato, casos de borda, ISINs fictícios
│   │   ├── test_validar_datas.py   # Coerência, formatos BR/ISO, campos obrigatórios por tipo
│   │   ├── test_validar_valores.py # Regras JCP/Dividendo, limites de ratio, classificação
│   │   └── test_golden_repo.py     # Lookup exato, fuzzy, normalização de CNPJ
│   └── pipeline/
│       ├── test_confianca.py       # Penalidades, propagação de falhas, cálculo de nível
│       └── test_serializacao.py    # Schema JSON, campos nulos, arquivo em disco
└── integration/
    └── test_api.py                 # Todos os endpoints com dependências mockadas
```

---

## Infraestrutura

### PostgreSQL via Docker

```yaml
# docker-compose.yml
services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: asset
      POSTGRES_PASSWORD: asset_pass
      POSTGRES_DB: asset_servicing
    ports:
      - "5432:5432"
    healthcheck:
      test: pg_isready -U asset -d asset_servicing
```

O schema é criado automaticamente na inicialização da API (`Base.metadata.create_all`). Não há migrações Alembic necessárias para subir o projeto pela primeira vez.

---

## Princípios SOLID Aplicados

| Princípio | Onde aparece |
|---|---|
| **S** — Single Responsibility | Cada estágio do pipeline faz exatamente uma coisa. Cada tool de validação tem uma única responsabilidade. |
| **O** — Open/Closed | Adicionar um novo provedor de LLM = criar um novo adapter, sem modificar `LLMPort` ou qualquer regra de domínio. |
| **L** — Liskov Substitution | `FakeLLM`, `FakeRegistroRepo` e `FakeRenderer` nos testes substituem os adapters reais sem quebrar o comportamento esperado. |
| **I** — Interface Segregation | `GoldenRepoPort` tem apenas métodos de leitura; `RegistroRepoPort` tem apenas métodos de persistência. Nenhum adapter é forçado a implementar operações que não usa. |
| **D** — Dependency Inversion | O pipeline e o agente dependem de `LLMPort`, `GoldenRepoPort`, etc. — nunca de `LiteLLMAdapter` ou `InMemoryGoldenRepo` diretamente. A injeção ocorre na camada de API via `deps.py`. |

---

## Diagrama de Dependências entre Módulos

```
app/api/routes/          ← depende de →   app/schemas/
      │                                    app/pipeline/processor
      │                                    app/api/deps
      ▼
app/api/deps/            ← depende de →   app/adapters/*
                                           app/config

app/pipeline/processor   ← depende de →   app/pipeline/{ingestion, extraction, confidence,
                                                         routing, serialization}
                                           app/domain/ports  (nunca de adapters!)

app/pipeline/extraction  ← depende de →   app/agent/orchestrator
                                           app/domain/entities

app/agent/orchestrator   ← depende de →   app/agent/tools
                                           app/domain/ports

app/agent/tools          ← depende de →   app/domain/ports
                                           (puro Python — sem libs externas)

app/adapters/*           ← depende de →   app/domain/ports  (implementam)
                                           libs externas (litellm, fitz, rapidfuzz, sqlalchemy)

app/domain/              ← depende de →   NADA EXTERNO (Python puro)
```

A seta mais importante: **`domain/` não tem seta saindo para adapters**. É o núcleo isolado que garante testabilidade e longevidade do sistema.
