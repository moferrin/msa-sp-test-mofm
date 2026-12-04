# Documento de Solución Arquitectónica — Microservicio de Disponibilidad de Atención en Agencias (`msa-sp-test-mofm`)

Este documento presenta el diseño arquitectónico, las decisiones técnicas y los compromisos evaluados para el microservicio de consulta de agencias habilitadas y disponibilidad de atención comercial (**Apertura de Cuentas**, **Créditos** e **Inversiones**) de **Banco Pichincha**, implementado bajo un enfoque **Contract-First (OpenAPI 3.1)**, alineado a **BIAN v12.0** y estructurado con **Arquitectura Hexagonal (Ports & Adapters)** en Python 3.12+.

---

## 1. Diseño BIAN

### 1.1 Selección de Service Domains

El microservicio se diseña alrededor de **un Service Domain principal** y **un Service Domain de soporte** dentro del área de negocio *Channels / Distribution* del marco BIAN v12.0:

1. **Service Domain principal — `Branch Location Operations`**:
   - **Functional Pattern**: *Operate*.
   - **Control Record**: `BranchLocationOperatingSession`.
   - **Responsabilidad**: gestionar y consultar el estado operativo diario de una agencia física, incluyendo la capacidad y disponibilidad de franjas horarias de atención comercial por fecha y categoría de servicio (`ACCOUNT_OPENING`, `CREDITS`, `INVESTMENTS`).
2. **Service Domain de soporte — `Branch Location Management` (respaldado por `Location Data Management`)**:
   - **Functional Pattern**: *Manage*.
   - **Control Record**: `BranchLocation` / `BranchLocationDirectory`.
   - **Responsabilidad**: administrar y consultar el catálogo maestro de agencias físicas habilitadas, sus metadatos geográficos (ciudad, provincia, región de Ecuador), horarios de atención, estado operativo (`enabled`) y servicios comerciales soportados.

### 1.2 Justificación técnica frente a otras alternativas BIAN

- **`Customer Servicing` / `Contact Routing`**: estos dominios gobiernan sesiones activas de interacción con el cliente y el enrutamiento en tiempo real de contactos (call center, chat, atención en ventanilla en curso), no la consulta agregada de capacidad disponible por agencia y fecha futura.
- **`Point of Service`**: se orienta a la operación de terminales físicos y estaciones de atención (POS/cajas), con un nivel de granularidad de dispositivo que no corresponde a la planificación de atención comercial de sucursales.
- **Separación `Management` vs. `Operations`**: separar la gestión del catálogo de sucursales (*Branch Location Management*, datos semiestáticos) de la operación diaria de disponibilidad (*Branch Location Operations*, datos dinámicos y volátiles) permite aplicar políticas diferenciadas de caché (600 s vs. 45 s), tolerancia a fallos y evolución independiente si en el futuro el catálogo migra a un microservicio maestro dedicado.

### 1.3 Mapeo a endpoints y metadatos OpenAPI 3.1

Los contratos en `openapi/openapi.yaml` documentan explícitamente la trazabilidad BIAN mediante extensiones `x-bian-release`, `x-bian-service-domain`, `x-bian-functional-pattern` y `x-bian-control-record`:

| Endpoint REST | Operación (`operationId`) | Service Domain BIAN | Control Record | Propósito |
|---|---|---|---|---|
| `GET /api/v1/branches` | `listBranches` | Branch Location Management | `BranchLocationDirectory` | Descubrir agencias habilitadas filtradas por `city`, `province`, `region` y `service_type` (AND lógico). |
| `GET /api/v1/branches/{branch_id}` | `getBranchById` | Branch Location Management | `BranchLocation` | Obtener metadatos completos de una agencia habilitada (404 si no existe o está inactiva). |
| `GET /api/v1/branches/{branch_id}/availability` | `getBranchAvailability` | Branch Location Operations | `BranchLocationOperatingSession` | Consultar disponibilidad consolidada vía Scatter-Gather para una fecha ISO 8601 y servicio opcional. |
| `GET /api/v1/cache/stats` | `getCacheStats` | Observabilidad (transversal) | — | Exponer métricas operativas de la caché (`hits`, `misses`, `evictions`, `entries`, `hit_rate`). |
| `GET /health/liveness`, `GET /health/readiness` | `getLiveness`, `getReadiness` | Observabilidad (transversal) | — | Sondas públicas de vida y disponibilidad de catálogo, caché y circuitos de proveedores. |

---

## 2. Arquitectura

### 2.1 Arquitectura Hexagonal (Ports & Adapters)

El proyecto adopta **Arquitectura Hexagonal** bajo el árbol `app/`, organizando el código según la regla de inversión de dependencias: todas las dependencias apuntan hacia el núcleo de dominio, nunca desde el núcleo hacia infraestructura.

```mermaid
flowchart LR
    subgraph Input["Infrastructure · Input Adapters (REST / ASGI)"]
        MW["Middlewares ASGI\nCorrelation · SecurityHeaders · RateLimit"]
        RT["Routers FastAPI\nbranches.py · health.py"]
        SCH["Schemas Pydantic v2\nextra='forbid'"]
        ERR["RFC 7807 Handlers\nproblem_details.py"]
    end

    subgraph App["Application Layer"]
        INP["Inbound Ports (Protocol)\nGetBranchAvailabilityUseCase\nListBranchesUseCase · GetBranchUseCase\nHealthCheckUseCase · CacheStatsUseCase"]
        SVC["Application Services\nAvailabilityService\nBranchDirectoryService\nObservabilityService"]
        OUTP["Outbound Ports (Protocol)\nBranchRepositoryPort\nAvailabilityProviderPort\nCachePort"]
    end

    subgraph Dom["Pure Domain (Python stdlib only)"]
        MOD["Frozen Models & Types\nBranch · AvailabilitySlot\nBranchAvailability · ServiceType · Region"]
        EXC["Domain Exceptions\nBranchNotFoundError\nInvalidQueryDateError\nAllProvidersFailedError"]
    end

    subgraph Output["Infrastructure · Output Adapters"]
        REPO["InMemoryBranchRepository"]
        CACHE["MemoryCacheAdapter\nTTL + Singleflight"]
        PROV["Providers A / B (defusedxml) / C\nBaseHttpProvider + CircuitBreaker"]
    end

    MW --> RT --> SCH
    RT --> INP
    SVC -. implementa .-> INP
    SVC --> OUTP
    SVC --> Dom
    REPO -. implementa .-> OUTP
    CACHE -. implementa .-> OUTP
    PROV -. implementa .-> OUTP
    RT -. errores .-> ERR
```

### 2.2 Distribución de capas en el repositorio

- **Dominio puro (`app/domain/`)**: contiene exclusivamente tipos enumerados (`ServiceType`, `Region`, `AvailabilityStatus`, `SlotStatus`, `ProviderStatus`, `CircuitState`), entidades inmutables (`@dataclass(frozen=True, slots=True)`) y jerarquía de excepciones de dominio en `app/domain/exception/errors.py`. Utiliza únicamente la biblioteca estándar de Python (`dataclasses`, `enum`, `datetime`).
- **Aplicación (`app/application/`)**: define puertos de entrada (`port/input/`) y salida (`port/output/`) como `typing.Protocol` estructurales de Python, junto con los servicios de orquestación (`AvailabilityService`, `BranchDirectoryService`, `ObservabilityService`). No importa FastAPI, Pydantic, `httpx`, `tenacity` ni `defusedxml`.
- **Infraestructura (`app/infrastructure/`)**:
  - `config/`: configuración validada con `pydantic-settings` (`settings.py`), logging JSON estructurado con enmascaramiento de secretos (`logging.py`) y contenedor de inyección de dependencias (`container.py`).
  - `exception/`: construcción y mapeo de errores a RFC 7807 `ProblemDetails` (`problem_details.py`, `handlers.py`).
  - `input/adapter/rest/`: routers, esquemas estrictos Pydantic v2, autenticación `X-API-Key`, proveedores de dependencias (`dependencies.py`) y middlewares ASGI puros.
  - `output/adapter/`: catálogo en memoria (`InMemoryBranchRepository`), caché con TTL monotónico y singleflight (`MemoryCacheAdapter`) y adaptadores HTTP/XML resilientes (`CircuitBreaker`, `BaseHttpProvider`, `ProviderAAdapter`, `ProviderBAdapter`, `ProviderCAdapter`).

### 2.3 Justificación frente a una arquitectura en capas tradicional (N-Tier / MVC)

En una arquitectura tradicional en capas, la lógica de negocio suele acoplarse directamente a los esquemas de entrada/salida del framework web, a los clientes HTTP concretos o al motor de caché/persistencia. En un integrador multiproveedor bancario esto introduce alto riesgo de propagación de cambios cuando un proveedor legacy altera su XML o cuando se reemplaza la caché en memoria por Redis. Con Arquitectura Hexagonal:

1. **Aislamiento del dominio**: el núcleo de negocio permanece inmune a cambios en FastAPI, Pydantic, Redis o protocolos externos.
2. **Sustituibilidad real**: migrar de `MemoryCacheAdapter` a Redis o de `InMemoryBranchRepository` a PostgreSQL requiere implementar un nuevo adaptador para `CachePort` o `BranchRepositoryPort` y registrarlo en `container.py`, sin modificar una sola línea de `app/application/` ni `app/domain/`.
3. **Verificación automática de pureza**: el cumplimiento de las reglas de dependencia se valida en cada ejecución de pruebas mediante inspección AST en `tests/unit/test_domain_and_services.py` (verificando que `app/domain/` solo importe stdlib, `app/application/` no importe infraestructura ni frameworks, y los routers solo dependan de puertos de entrada).

---

## 3. Patrones de diseño

Cada patrón implementado responde a un problema concreto de ingeniería:

| Patrón | Implementación en el repositorio | Problema concreto que resuelve |
|---|---|---|
| **Ports & Adapters** | `app/application/port/{input,output}/*.py` (`Protocol`) + `app/infrastructure/{input,output}/adapter/` | Desacopla las reglas de negocio de FastAPI, `httpx`, XML, repositorio en memoria y caché, permitiendo pruebas unitarias rápidas con *fakes* y reemplazo de infraestructura sin tocar casos de uso. |
| **Anti-Corruption Layer (ACL)** | `ProviderAAdapter`, `ProviderBAdapter`, `ProviderCAdapter` | Traduce tres formatos heterogéneos (JSON anidado `schedule.services[].windows[]`, XML legacy con códigos `APERTURA_CTA`/`CRED_COM`/`INV_BANC` y estados en español `DISPONIBLE`/`LIMITADO`, y JSON plano `items[]`) hacia un modelo de dominio canónico (`AvailabilitySlot`), evitando contaminar el dominio con contratos externos. |
| **Scatter-Gather / Aggregator** | `AvailabilityService._scatter_gather` (`asyncio.gather`) | Consulta concurrentemente los tres proveedores reduciendo la latencia total al tiempo del proveedor más lento (en lugar de la suma secuencial), fusiona resultados, ordena cronológicamente y degrada a `PARTIAL` ante fallos aislados. |
| **Cache-Aside + Singleflight** | `MemoryCacheAdapter.get_or_load` + `AvailabilityService` / `BranchDirectoryService` | Reduce la carga sobre proveedores externos y la latencia de respuesta manteniendo la lógica de caché detrás de `CachePort`. El bloqueo por clave (`asyncio.Lock` con verificación doble) evita el efecto *cache stampede* cuando múltiples solicitudes concurrentes expiran simultáneamente. |
| **Circuit Breaker + Retry + Timeout** | `CircuitBreaker`, `BaseHttpProvider` (`tenacity` + `httpx.Timeout`) | Aísla fallos de proveedores inestables (especialmente el Proveedor C), recupera errores transitorios (5xx/timeouts) mediante *exponential backoff con jitter*, evita reintentar errores deterministas (4xx o XXE) y corta el tráfico de forma rápida (`OPEN`) para prevenir fallos en cascada. |
| **Composition Root / DI Container** | `AppContainer` y `build_container` en `app/infrastructure/config/container.py` + `dependencies.py` | Centraliza la construcción del grafo de objetos, el ciclo de vida del `httpx.AsyncClient` compartido (`lifespan` en `app/main.py`) y la inyección por puerto hacia FastAPI, facilitando pruebas ASGI deterministas sin sockets reales. |
| **RFC 7807 Problem Details** | `app/infrastructure/exception/problem_details.py` y `handlers.py` | Uniformiza todos los errores `4xx` y `5xx` bajo `application/problem+json` con URNs corporativos (`urn:pichincha:error:*`), `correlation_id`, detalles por campo en `422` y sanitización total en `500`. |

---

## 4. Estrategia de integración

### 4.1 Conectividad asíncrona y proveedores heterogéneos

El microservicio mantiene un único `httpx.AsyncClient` compartido en `AppContainer` (`max_connections=100`, `max_keepalive_connections=20`, `follow_redirects=False`), cerrado de forma ordenada en el evento `lifespan` de FastAPI. Las tres integraciones externas se ejecutan localmente mediante simuladores independientes en `providers_sim/` (lanzables con `uv run python providers_sim/run_providers.py`):

| Proveedor | Puerto | Endpoint simulado | Protocolo / Formato | Perfil operativo |
|---|---|---|---|---|
| **Proveedor A** | `8001` | `GET /provider-a/v1/availability` | HTTP/REST JSON anidado | Rápido y estable (20–40 ms) |
| **Proveedor B** | `8002` | `GET /provider-b/v1/slots` | HTTP/XML legacy (`application/xml`) | Latencia media (80–140 ms), soporte de códigos legacy y parsing seguro con `defusedxml` |
| **Proveedor C** | `8003` | `GET /provider-c/v1/appointments/availability` | HTTP/REST JSON plano | Inestable (120–280 ms, modos `normal`, `flaky`, `always_502/503/504`, `timeout`) |

### 4.2 Flujo Scatter-Gather, resiliencia y propagación de contexto

```mermaid
sequenceDiagram
    participant C as Cliente
    participant API as FastAPI + Middlewares
    participant SVC as AvailabilityService
    participant CACHE as CachePort (45s)
    participant PA as Proveedor A (JSON)
    participant PB as Proveedor B (XML)
    participant PC as Proveedor C (Inestable)

    C->>API: GET /api/v1/branches/BR-001/availability?date=... (X-API-Key, X-Correlation-ID)
    API->>SVC: execute(branch_id, date, service_type)
    SVC->>SVC: Validar rango de fecha y agencia habilitada
    SVC->>CACHE: get_or_load(key, ttl=45s, should_cache=COMPLETE)
    alt Cache MISS (per-key asyncio.Lock)
        par Scatter-Gather (asyncio.gather + X-Correlation-ID)
            SVC->>PA: CB -> httpx (connect=1s, read=2s) -> retry <=3 -> JSON ACL
            SVC->>PB: CB -> httpx (connect=1s, read=2s) -> retry <=3 -> defusedxml ACL
            SVC->>PC: CB -> httpx (connect=1s, read=2s) -> retry <=3 -> JSON ACL
        end
        PA-->>SVC: ProviderResult(OK, slots)
        PB-->>SVC: ProviderResult(OK, slots)
        PC-->>SVC: ProviderResult(TIMEOUT | ERROR | CIRCUIT_OPEN)
        SVC->>SVC: Consolidar, ordenar por hora y evaluar COMPLETE / PARTIAL / 503
    end
    API-->>C: 200 OK (COMPLETE o PARTIAL) + X-Cache + X-Cache-TTL + X-Correlation-ID
```

### 4.3 Políticas de timeouts, reintentos, circuitos y degradación

- **Timeouts diferenciados**: `connect=1.0s` y `read=2.0s` configurables vía entorno (`PROVIDER_CONNECT_TIMEOUT_SECONDS`, `PROVIDER_READ_TIMEOUT_SECONDS`), evitando que un socket colgado bloquee el *event loop*.
- **Reintentos acotados (`tenacity`)**: hasta `3` intentos con espera exponencial + *jitter* (`0.15s` a `1.0s`) exclusivamente ante errores transitorios (`httpx.TimeoutException`, `httpx.TransportError` y HTTP `500/502/503/504`). Los errores `4xx` y las violaciones de seguridad XML **nunca se reintentan** (fallan en 1 solo intento).
- **Circuit Breaker independiente por proveedor**: máquina de estados `CLOSED -> OPEN -> HALF_OPEN -> CLOSED` (`CircuitBreaker`). Tras `3` fallos consecutivos (`PROVIDER_CB_FAILURE_THRESHOLD`), el circuito se abre durante `30s` (`PROVIDER_CB_RECOVERY_TIMEOUT_SECONDS`) rechazando tráfico sin I/O de red (`ProviderStatus.CIRCUIT_OPEN`), sin afectar a los demás proveedores. Al vencer el enfriamiento, permite exactamente una sonda de recuperación en `HALF_OPEN`.
- **Propagación de `X-Correlation-ID`**: `CorrelationMiddleware` vincula el identificador recibido (o genera un UUID) en un `ContextVar` (`app/infrastructure/config/logging.py`), permitiendo que `BaseHttpProvider._build_headers()` lo reenvíe automáticamente a los 3 proveedores y que `structlog` lo incluya en cada evento JSON.
- **Degradación elegante**:
  - `3/3` proveedores exitosos → HTTP `200`, `completeness_status: "COMPLETE"`, `warnings: []`.
  - `1–2/3` proveedores exitosos → HTTP `200`, `completeness_status: "PARTIAL"`, slots de proveedores sanos y arreglo `warnings` indicando `provider_id`, `status` y motivo.
  - `0/3` proveedores exitosos → `AllProvidersFailedError` mapeado a HTTP `503 Service Unavailable` (`application/problem+json`) sin fabricar datos.

---

## 5. Estrategia de caché

### 5.1 Patrón Cache-Aside con TTL diferenciado

La caché se integra en la capa de aplicación mediante el puerto `CachePort`, permitiendo políticas diferenciadas según la volatilidad del recurso:

| Recurso | Servicio | Formato de clave determinística | TTL por defecto | Política |
|---|---|---|---|---|
| Listado de agencias | `BranchDirectoryService` | `branches:list:city={c}:province={p}:region={r}:service={s}` | `600 s` | Filtros recortados y normalizados a minúsculas; catálogo semiestático. |
| Detalle de agencia | `BranchDirectoryService` | `branches:detail:{BRANCH_ID}` | `600 s` | Normalización de ID en mayúsculas; no se cachean respuestas `404`. |
| Disponibilidad `COMPLETE` | `AvailabilityService` | `availability:{BRANCH_ID}:{YYYY-MM-DD}:{SERVICE\|ALL}` | `45 s` | Alta volatilidad; reduce llamadas redundantes manteniendo frescura operativa. |
| Disponibilidad `PARTIAL` | `AvailabilityService` | — (`should_cache` retorna `False`) | `0 s` (no cacheado) | Evita envenenar la caché durante 45 s con datos incompletos una vez que el proveedor degradado se recupera. |

### 5.2 Prevención de *Cache Stampede* (Singleflight) y diseño interno

`MemoryCacheAdapter` (`app/infrastructure/output/adapter/cache/memory_cache.py`) implementa:

1. **Singleflight por clave con verificación doble**: ante un `MISS`, las corrutinas concurrentes que solicitan la misma clave adquieren el mismo `asyncio.Lock` específico de esa clave; únicamente la primera ejecuta el `loader` (Scatter-Gather), mientras las demás revalidan la caché al liberarse el bloqueo y reciben un `HIT` inmediato. Claves distintas utilizan bloqueos independientes y se ejecutan en paralelo sin contención global. Un contador de referencias (`_key_waiters`) elimina los bloqueos sin esperas para evitar fugas de memoria.
2. **Reloj monotónico y política LRU**: las expiraciones se evalúan con `time.monotonic()` (inmune a ajustes del reloj del sistema operativo) y el almacenamiento usa `OrderedDict` con desalojo LRU acotado (`CACHE_MAX_ENTRIES=1024`).
3. **Observabilidad e intercambiabilidad**: cada respuesta de negocio incluye `X-Cache` (`HIT`/`MISS`), `X-Cache-TTL` (segundos restantes o `0` si no se cacheó) y `X-Cache-Backend` (`memory`), complementados por `GET /api/v1/cache/stats`. Para migrar a Redis en producción basta implementar `CachePort` (por ejemplo, `RedisCacheAdapter`) sin alterar los servicios de aplicación.

---

## 6. Seguridad

El microservicio implementa un modelo de **defensa en profundidad** en todos los bordes de entrada y salida:

1. **Validación estricta de entrada y contratos**:
   - Todos los DTOs de `app/infrastructure/input/adapter/rest/schemas/` y `ProblemDetails` usan Pydantic v2 con `ConfigDict(extra="forbid")`, rechazando campos no declarados.
   - Los parámetros de ruta y consulta aplican patrones estrictos (`branch_id`: `^[A-Za-z0-9\-_]+$`, filtros geográficos: `^[A-Za-zÀ-ÿ0-9 .\-]+$`, longitud máxima `80`, enums controlados para `region` y `service_type`).
   - Las fechas se validan en formato ISO 8601 y contra límites de negocio (`hoy <= date <= hoy + 90 días`) **antes** de realizar llamadas de red a los proveedores, devolviendo HTTP `422` RFC 7807 con detalle por campo.
2. **Autenticación `X-API-Key` en tiempo constante**:
   - `verify_api_key` (`app/infrastructure/input/adapter/rest/security.py`) exige `X-API-Key` en todos los endpoints de negocio (`/api/v1/*`) y compara la clave contra las configuradas utilizando `hmac.compare_digest` para mitigar ataques de temporización (*timing attacks*). Solo `/health/liveness` y `/health/readiness` permanecen públicos para sondas de orquestación.
3. **Rate Limiting por cliente**:
   - `RateLimitMiddleware` (`app/infrastructure/input/adapter/rest/middlewares/rate_limit.py`) aplica una ventana deslizante configurable (`60 req/min` por defecto) indexada por el hash SHA-256 truncado de la `X-API-Key` (evitando almacenar la clave en claro en memoria) o la IP del cliente. Al exceder la cuota retorna HTTP `429` en formato RFC 7807 con cabecera `Retry-After`. Las rutas `/health/*` están exentas para no interferir con Kubernetes/load balancers.
4. **Cabeceras de seguridad defensivas**:
   - `SecurityHeadersMiddleware` y `build_problem_response` inyectan en **toda** respuesta (`200`, `4xx` y `5xx`, incluyendo excepciones `500` manejadas fuera del stack de middlewares): `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Strict-Transport-Security: max-age=31536000; includeSubDomains`, `Content-Security-Policy: default-src 'none'` y `Cache-Control: no-store`.
5. **Protección contra XXE y expansión de entidades en XML**:
   - `ProviderBAdapter` utiliza obligatoriamente `defusedxml.ElementTree.fromstring(..., forbid_dtd=True, forbid_entities=True, forbid_external=True)`, bloqueando declaraciones `<!DOCTYPE>`, entidades externas (`XXE`) y ataques *Billion Laughs*. Cualquier intento genera `ProviderXmlSecurityError` sin reintento ni exposición de detalles internos del parser, degradando limpiamente el resultado a `PARTIAL`.
6. **Sanitización de errores y registros estructurados sin secretos**:
   - Los errores no controlados devuelven HTTP `500` con un mensaje genérico (`"An unexpected internal error occurred."`) y `correlation_id`, sin *stack traces* ni datos internos.
   - `app/infrastructure/config/logging.py` emite logs JSON vía `structlog` e incluye un procesador `_scrub_secrets` que reemplaza por `[REDACTED]` tanto claves sensibles (`x-api-key`, `authorization`, `secret`, `token`, `password`) como cualquier ocurrencia textual de las API keys registradas.

---

## 7. Decisiones que volvería a tomar distinto (Evolución hacia producción / v2)

El alcance actual cumple los objetivos funcionales y no funcionales para un despliegue autocontenido y verificable localmente. Para una evolución hacia producción multi-réplica de alto tráfico en Banco Pichincha, se aplicarían cinco cambios arquitectónicos concretos:

1. **Caché y Rate Limiting distribuidos con Redis**:
   - *Limitación actual*: `MemoryCacheAdapter` y `RateLimitMiddleware` mantienen estado en memoria local del proceso. Con múltiples réplicas en Kubernetes, cada pod tendría su propia caché (menor *hit rate* y mayor presión sobre los proveedores) y la cuota de 60 rpm se multiplicaría por el número de réplicas.
   - *Evolución v2*: implementar un `RedisCacheAdapter` sobre el mismo `CachePort` (combinando singleflight local con coordinación en Redis) y un rate limiter distribuido con scripts Lua atómicos en Redis (o delegado al API Gateway corporativo como Kong/Apigee).
2. **Autenticación basada en OAuth 2.0 / OIDC + mTLS en lugar de API Key estática**:
   - *Limitación actual*: las claves estáticas en variables de entorno dificultan la rotación automatizada, la revocación granular por consumidor y el control de permisos por operación.
   - *Evolución v2*: validar tokens JWT emitidos por el Identity Provider corporativo mediante JWKS rotativos con scopes alineados a BIAN (`branch.directory:read`, `branch.availability:read`), complementado con mTLS entre microservicios dentro del *service mesh*.
3. **Observabilidad completa con OpenTelemetry y métricas Prometheus**:
   - *Limitación actual*: se cuenta con logs JSON correlacionados (`X-Correlation-ID`), cabeceras de latencia (`X-Response-Time-Ms`), sondas `/health/*` y `/api/v1/cache/stats`, pero no con trazas distribuidas estándar ni series temporales para alertas SLO.
   - *Evolución v2*: instrumentar FastAPI y `httpx` con OpenTelemetry (propagación W3C `traceparent` hacia los proveedores) y exportar métricas Prometheus (`/metrics`) con histogramas de latencia p95/p99 por proveedor, tasa de degradación `PARTIAL`, transiciones de Circuit Breaker y *cache hit ratio*.
4. **Persistencia del catálogo en PostgreSQL e invalidación orientada a eventos**:
   - *Limitación actual*: `InMemoryBranchRepository` carga un catálogo estático en memoria y depende de un TTL fijo de 600 s para refrescar cambios.
   - *Evolución v2*: persistir el directorio maestro en PostgreSQL (con réplicas de lectura) e invalidar selectivamente las claves `branches:*` en Redis mediante eventos de dominio o CDC (*Change Data Capture* con Debezium/Kafka) al habilitar, deshabilitar o modificar horarios de una agencia.
5. **Contract Testing automatizado en CI/CD y patrón Bulkhead por proveedor**:
   - *Limitación actual*: la alineación de contratos se verifica con pruebas ASGI y validación de rutas/operaciones contra `openapi/*.yaml`, y todos los proveedores comparten el mismo pool de conexiones de `httpx`.
   - *Evolución v2*: incorporar pruebas basadas en contrato (*property-based / fuzz testing* con Schemathesis y *consumer-driven contracts* con Pact) en el pipeline CI/CD, además de añadir un patrón **Bulkhead** (`asyncio.Semaphore` y cuotas de pool por proveedor) para impedir que la saturación de un proveedor lento consuma conexiones destinadas a proveedores sanos.
