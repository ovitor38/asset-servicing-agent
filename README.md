# Asset Servicing — Agente de Eventos Corporativos

Agente code-first que recebe lotes de avisos de eventos corporativos em PDF e produz registros estruturados, validados e auditáveis para operações de Asset Servicing (custódia, cálculo de provento, conciliação, base regulatória).

---

## Sumário

- [Instruções de execução](#instruções-de-execução)
- [Decisões de arquitetura](#decisões-de-arquitetura)
- [O que decidimos NÃO fazer (e por quê)](#o-que-decidimos-não-fazer-e-por-quê)
- [Premissas documentadas](#premissas-documentadas)
- [Endpoints da API](#endpoints-da-api)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Testes](#testes)

---

## Instruções de execução

### Pré-requisitos

- Python 3.11+
- Docker + Docker Compose
- `uv` ou `pip` para instalação de dependências

### 1. Clonar e configurar variáveis de ambiente

```bash
cp .env.example .env
# Edite .env com sua chave de API (GEMINI_API_KEY, OPENAI_API_KEY ou OPENROUTER_API_KEY)
# e ajuste LLM_PROVIDER + LLM_MODEL conforme o provedor escolhido
```

### 2. Subir o banco de dados

```bash
docker compose up -d
# Aguarda o healthcheck do Postgres (automático)
```

### 3. Instalar dependências

```bash
pip install -e ".[dev]"
```

### 4. Iniciar a API

```bash
uvicorn app.main:app --reload
# Acesse: http://localhost:8000/docs
```

### 5. Processar um único documento

```bash
curl -X POST http://localhost:8000/documents/ \
     -F "file=@../documents/01_energetica_vale_tiete_dividendo.pdf"
```

### 6. Executar testes

```bash
pytest -v --cov=app
```

---

## Decisões de arquitetura

### Padrão: Pipeline auditável + núcleo Hexagonal com validação agentic

**Por quê dois padrões combinados?**

O domínio do case tem requisitos conflitantes: *auditabilidade determinística* (erro = prejuízo financeiro) e *flexibilidade agentic* (o modelo decide quando validar). A combinação resolve o conflito:

- **Pipeline como espinha dorsal** (`ingestão → extração → confiança → roteamento → serialização`) garante ordem explícita, rastreabilidade por estágio e facilidade de debug.
- **Hexagonal nas bordas** (ports/adapters para LLM, PDF, golden records, banco) isola o domínio de infraestrutura e permite trocar de provedor de IA, banco ou leitor de PDF sem tocar em nenhuma regra de negócio.
- **Validação agentic** apenas no estágio de extração: o modelo recebe *todas* as tools e decide quais chamar. O *veredito* de cada validação, porém, é computado por código Python determinístico — nunca confiamos a avaliação financeira à palavra do modelo.

```
Ingestão → [Agente: Extração + Tool-calling] → Confiança → Roteamento → Serialização
                └─ modelo decide quando usar cada tool
                └─ tool executa código Python e retorna resultado
                └─ resultado entra no audit trail
```

### Agnóstico de provedor (OpenAI / Gemini / OpenRouter)

Implementado via **`litellm`** que normaliza a interface de tool-calling no padrão OpenAI para os três provedores. Trocar de modelo = mudar `LLM_PROVIDER` e `LLM_MODEL` no `.env`. Nenhum código de domínio muda.

**Trade-off documentado:** litellm é uma dependência a mais e pode atrasar o acesso a features exclusivas de um provedor. Se necessário, basta escrever um adapter dedicado atrás do mesmo `LLMPort`.

### Entrada multimodal via imagem (não extração de texto)

Os PDFs do lote usam fontes com CMap customizado (subset). Extração de texto via `pypdf`/`pdfplumber` retorna caracteres embaralhados. A solução: renderizar cada página como PNG via `PyMuPDF` (150 DPI) e enviá-la ao modelo como `image_url` — o mesmo caminho que cobre PDFs nativos *e* o documento escaneado (`07_telecom_norte_jcp_SCAN.pdf`).

**Custo:** mais tokens por chamada vs. extração de texto. **Benefício:** pipeline uniforme para os dois tipos, sem dependência de Poppler ou Tesseract.

### Confiança híbrida

A confiança de cada campo é calculada em dois momentos:

1. **Auto-reportada pelo LLM** durante a extração (0.0–1.0 por campo).
2. **Ajustada deterministicamente** pelo estágio de confiança: campos cujas validações falharam recebem penalidade de −0.25.

A confiança geral é a média ponderada dos campos presentes. O limiar de roteamento (`CONFIDENCE_THRESHOLD`, padrão 0.75) é configurável via `.env`.

### Persistência: PostgreSQL (Docker) + golden records em memória

- **Golden records:** 12 linhas → carregadas em memória na inicialização. Lookup por ISIN/ticker/CNPJ exato + fuzzy match no nome do emissor via `rapidfuzz`. Sem banco vetorial (ver seção abaixo).
- **Postgres:** registros processados, audit trail de tool-calls e fila de revisão humana. Schema usa `JSONB` para o payload do registro (schema do output pode evoluir sem migrações) e colunas estruturadas para status/filtros.

---

## O que decidimos NÃO fazer (e por quê)

| Decisão | Motivo |
|---|---|
| **Banco vetorial (pgvector / Pinecone)** | Validação contra o golden é *match exato/fuzzy* em 12 linhas. Embeddings adicionariam latência e imprecisão sem ganho real. Faria sentido apenas com uma base de milhares de emissores e necessidade de desambiguação semântica. |
| **OCR dedicado (Tesseract / AWS Textract)** | O modelo multimodal cobre tanto PDFs nativos quanto escaneados pelo mesmo caminho. Adicionar um pipeline de OCR separado duplica a complexidade sem vantagem para o caso. |
| **Fine-tuning** | Os documentos são sintéticos modelados em avisos reais. Um modelo de propósito geral com prompt especializado performa bem e é imediatamente auditável — fine-tuning exigiria dataset rotulado e ciclo de treino, inviável no prazo. |
| **Agente completamente livre (loop sem estágios)** | Em contextos financeiros, "o agente decide tudo" cria comportamento difícil de auditar e reproduzir. O estágio de roteamento, por exemplo, é determinístico por design: a regra de revisão humana não é delegada ao LLM. |
| **Interface web de revisão** | Fora do escopo mínimo do case. A fila de revisão humana está disponível via `GET /review` e `POST /review/{id}/resolve`. |
| **Processamento assíncrono / filas (Celery/Redis)** | O volume atual de documentos não justifica a complexidade de filas. Paralelismo pode ser adicionado trivialmente com `asyncio.gather` quando necessário. |

---

## Premissas documentadas

As seguintes premissas foram assumidas e devem ser registradas para auditoria:

1. **"Baixa confiança"** = confiança geral < 0,75 (configurável em `CONFIDENCE_THRESHOLD`) **ou** qualquer sinal determinístico falho (validação de ISIN, coerência de datas, match no golden).

2. **Critérios de roteamento para revisão humana** (qualquer um dispara):
   - Confiança geral abaixo do limiar
   - Qualquer validação determinística com falha
   - Qualquer campo obrigatório ausente (`emissor`, `isin`, `tipo_evento`)
   - Qualquer campo individual com confiança < 0,50
   - Agente explicitamente sinalizou necessidade de revisão

3. **Regras de coerência de datas** (padrão B3, simplificado):
   - `data_aprovacao ≤ data_com`
   - `data_ex ≥ data_com` (data ex = dia seguinte ao com, mas aceitamos = por aproximação)
   - `data_pagamento ≥ data_ex`
   - Para DIVIDENDO e JCP: ausência de `data_com`, `data_ex` ou `data_pagamento` é sinalizada como dado faltante

4. **Regra tributária simplificada**:
   - JCP: IRRF de 15% → `valor_líquido ∈ [0,82 × bruto, 0,88 × bruto]` (faixa aceita)
   - Dividendo: isento de IR para PF → `valor_líquido ≈ valor_bruto` (tolerância 0,1%)

5. **Emissor não encontrado no golden** → validação `buscar_no_golden` falha → documento roteado para revisão humana independentemente da confiança dos outros campos.

6. **Dígito verificador do ISIN**: algoritmo Luhn mod-10 aplicado à representação numérica do ISIN (letras convertidas por `ord(c) − 55`).

---

## Endpoints da API

| Método | Endpoint | Descrição |
|---|---|---|
| `GET` | `/health` | Health check |
| `POST` | `/documents/` | Processa um PDF (multipart upload) |
| `GET` | `/records/` | Lista todos os registros processados |
| `GET` | `/records/{record_id}` | Retorna registro específico com audit trail |
| `GET` | `/review/` | Lista documentos pendentes de revisão humana |
| `POST` | `/review/{record_id}/resolve` | Marca revisão como RESOLVED ou PENDING |

Documentação interativa disponível em `http://localhost:8000/docs` (Swagger UI).

---

## Estrutura do projeto

```
asset-servicing-agent/
├── app/
│   ├── domain/            # Entidades e ports (sem deps externas)
│   │   ├── entities.py    # CorporateEventRecord, ExtractedField, ValidationResult…
│   │   └── ports.py       # LLMPort, PDFRendererPort, GoldenRepoPort, RegistroRepoPort
│   ├── adapters/          # Implementações dos ports
│   │   ├── llm_litellm.py       # LLM agnóstico (Gemini/OpenAI/OpenRouter)
│   │   ├── pdf_pymupdf.py       # PDF → imagens PNG
│   │   ├── golden_memory.py     # golden_records.csv em memória + fuzzy
│   │   └── repo_postgres.py     # SQLAlchemy async + PostgreSQL
│   ├── agent/
│   │   ├── tools.py        # 5 tools de validação + schemas JSON + dispatcher
│   │   └── orchestrator.py # Loop de tool-calling do agente
│   ├── pipeline/
│   │   ├── ingestion.py    # Estágio 1: PDF → imagens
│   │   ├── extraction.py   # Estágio 2: agente → CorporateEventRecord
│   │   ├── confidence.py   # Estágio 3: ajuste híbrido de confiança
│   │   ├── routing.py      # Estágio 4: decisão de revisão humana
│   │   ├── serialization.py # Estágio 5: JSON de saída
│   │   └── processor.py    # Orquestrador do pipeline completo
│   ├── api/
│   │   ├── deps.py         # Injeção de dependências FastAPI
│   │   └── routes/         # documentos, registros, revisao
│   ├── schemas/
│   │   └── record.py       # Pydantic v2: schemas de entrada/saída da API
│   ├── config.py           # pydantic-settings: lê .env
│   └── main.py             # FastAPI app entry point
├── tests/
│   ├── unit/
│   │   ├── domain/         # Entidades e regras de domínio
│   │   ├── tools/          # Cada tool de validação isolada
│   │   └── pipeline/       # Confiança, roteamento, serialização
│   └── integration/        # Endpoints da API (LLM mockada)
├── output/                 # JSONs gerados por documento
├── docker-compose.yml
├── pyproject.toml
└── .env.example
```

---

## Testes

```bash
# Todos os testes
pytest -v

# Com cobertura
pytest --cov=app --cov-report=html

# Apenas unitários (sem I/O, sem LLM)
pytest tests/unit/ -v

# Apenas integração (API mockada)
pytest tests/integration/ -v
```

Os testes **não** fazem chamadas reais à LLM. O `FakeLLM` retorna respostas pré-construídas, tornando a suíte determinística e gratuita.
