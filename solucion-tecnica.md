# Solución Implementada

## 1. Diseño BIAN

### ¿Qué Service Domain seleccionarías para esta solución?

El Service Domain principal seleccionado es **Branch Location Operations** (Operaciones de Ubicación de Agencia), complementado a nivel de referencia por **Branch Location Management** y **Location Data Management** para la administración del catálogo de agencias y sus atributos geográficos.

### ¿Por qué?

La necesidad central del negocio es consultar en tiempo real la disponibilidad operativa de atención comercial dentro de cada agencia (para apertura de cuenta, créditos e inversiones). En el modelo de referencia BIAN, **Branch Location Operations** es precisamente el dominio encargado de la operación diaria de una agencia física, incluyendo la capacidad operativa y la disponibilidad de atención al cliente.

Por otro lado, la consulta de agencias habilitadas filtradas por ciudad, provincia, región o tipo de atención responde a datos de referencia y configuración de cobertura de la red física, que en BIAN corresponden a **Branch Location Management / Location Data Management**. Mantener **Branch Location Operations** como dominio principal evita mezclar responsabilidades con dominios transaccionales del core bancario (como apertura real de cuentas u originación de créditos) y permite exponer una API enfocada exclusivamente en disponibilidad y directorio de agencias.

---

## 2. Arquitectura

### Arquitectura utilizada

**Arquitectura Hexagonal (Ports & Adapters)**, aplicada de forma idiomática en Python con FastAPI y acompañada de un enfoque **Contract-First** con especificaciones OpenAPI 3.1 en `openapi/`.

La estructura del microservicio se organiza en tres capas principales dentro de `app/`:

- **`app/domain/`**: modelos de negocio (`Branch`, `AvailabilitySlot`, `BranchAvailability`), enums (`ServiceType`, `Region`, `AvailabilityStatus`) y excepciones propias, escritos únicamente con librería estándar de Python.
- **`app/application/`**: puertos de entrada y salida definidos con `typing.Protocol` (`port/input`, `port/output`) y servicios de aplicación (`AvailabilityService`, `BranchDirectoryService`, `ObservabilityService`) que orquestan los casos de uso sin conocer frameworks ni clientes HTTP.
- **`app/infrastructure/`**: adaptadores de entrada REST (FastAPI routers, schemas Pydantic v2, middlewares, autenticación y manejo global de errores) y adaptadores de salida (repositorio de agencias, caché en memoria y adaptadores HTTP/XML hacia los proveedores externos).

Adicionalmente, los tres proveedores simulados viven fuera de `app/` (en `providers_sim/`) y se ejecutan como servicios HTTP locales independientes para que la integración sea real a nivel de red.

### Justificación

El principal punto de cambio en este problema no es la lógica de negocio en sí, sino la heterogeneidad de los tres proveedores externos (distintos formatos, latencias, protocolos y modos de fallo). Una arquitectura en capas tradicional habría acoplado rápidamente los servicios de negocio a los payloads JSON/XML de cada proveedor y a detalles de infraestructura.

Con Arquitectura Hexagonal, el núcleo de negocio permanece aislado y fácil de probar mediante fakes en memoria. Si mañana un proveedor cambia su contrato, se reemplaza la caché local por Redis o se cambia el catálogo en memoria por PostgreSQL, solo se modifica o agrega el adaptador correspondiente sin tocar el dominio ni los casos de uso.

---

## 3. Patrones de diseño

### Patrones implementados y justificación

- **Ports & Adapters (Hexagonal)**: desacopla el dominio y los casos de uso de FastAPI, HTTP y el almacenamiento mediante contratos explícitos (`Protocol`).
- **Anti-Corruption Layer (ACL)**: cada proveedor tiene su propio adaptador (`provider_a_adapter`, `provider_b_adapter`, `provider_c_adapter`) encargado de traducir su formato y códigos propietarios al modelo canónico del dominio.
- **Scatter-Gather (Agregador asíncrono)**: `AvailabilityService` consulta en paralelo a los tres proveedores usando `asyncio.gather` y consolida los horarios en una única respuesta ordenada cronológicamente.
- **Cache-Aside con Singleflight**: se consulta primero la caché antes de ir a los proveedores o al repositorio, usando un `asyncio.Lock` por clave para coalescer peticiones concurrentes idénticas.
- **Circuit Breaker, Timeout y Retry con backoff exponencial**: encapsulados en `BaseHttpProvider` y `CircuitBreaker` para aislar fallos de red y proveedores inestables.
- **Dependency Injection Container**: `AppContainer` centraliza el ensamblado de adaptadores, cliente HTTP compartido y servicios de aplicación durante el ciclo de vida de FastAPI.
- **RFC 7807 (Problem Details)**: estandariza las respuestas de error HTTP con estructura uniforme y `correlation_id`.

### ¿Qué problema resolvió cada patrón?

| Patrón | Problema que resolvió |
|---|---|
| **Ports & Adapters** | Evitó el acoplamiento de la lógica de negocio con FastAPI, `httpx` y el mecanismo concreto de caché o repositorio, permitiendo pruebas unitarias rápidas y sin dependencias de red. |
| **Anti-Corruption Layer (ACL)** | Impidió que las diferencias de estructura (JSON anidado del Proveedor A, XML con códigos heredados como `APERTURA_CTA` del Proveedor B y JSON plano del Proveedor C) contaminaran el dominio. |
| **Scatter-Gather con degradación parcial** | Redujo la latencia total al tiempo del proveedor más lento en lugar de la suma de los tres, y evitó que la caída de un proveedor tumbara toda la consulta (devolviendo estado `PARTIAL` con los proveedores que sí respondieron). |
| **Cache-Aside + Singleflight** | Redujo llamadas repetitivas a proveedores externos y evitó el efecto *cache stampede* cuando múltiples clientes consultan la misma agencia y fecha al mismo tiempo tras expirar una entrada. |
| **Circuit Breaker + Timeout + Retry** | Protegió al microservicio frente a bloqueos por latencias altas y fallos en cascada del Proveedor C, reintentando solo fallos transitorios/5xx y abriendo el circuito cuando los errores son consecutivos. |
| **RFC 7807 Problem Details** | Eliminó respuestas de error inconsistentes y evitó filtrar detalles internos (stacktraces, URLs de proveedores o secretos) hacia el cliente. |

---

## 4. Estrategia de integración

### ¿Cómo se conectó a los proveedores externos?

La integración se realiza mediante un cliente HTTP asíncrono compartido (`httpx.AsyncClient`) gestionado en el contenedor de dependencias, con tres adaptadores independientes que heredan una base común de resiliencia (`BaseHttpProvider`):

1. **Proveedor A (`localhost:8001`)**: servicio REST rápido con respuesta JSON anidada.
2. **Proveedor B (`localhost:8002`)**: servicio estilo legacy que responde en XML con códigos propietarios de servicio y agencia.
3. **Proveedor C (`localhost:8003`)**: servicio REST con mayor latencia y fallos intermitentes configurables (`503` o timeouts) para probar resiliencia y degradación parcial.

Cada llamada hacia un proveedor aplica:
- **Timeouts explícitos**: `1.0s` de conexión y `2.0s` de lectura.
- **Reintentos acotados con `tenacity`**: hasta 3 intentos con *exponential backoff* + *jitter* únicamente ante errores de red, timeouts o HTTP `5xx` (nunca se reintentan errores `4xx` ni fallos de seguridad XML).
- **Circuit Breaker por proveedor**: se abre tras 3 fallos consecutivos y entra en estado `HALF_OPEN` tras 30 segundos para probar recuperación sin saturar al proveedor.
- **Propagación de trazabilidad**: cada petición saliente reenvía el encabezado `X-Correlation-ID`.
- **Degradación elegante**: si uno o dos proveedores fallan, la API responde `200 OK` con estado `PARTIAL` y advertencias saneadas por proveedor; solo si fallan los tres se responde `503 Service Unavailable`.

### ¿Qué protocolo utilizó?

Se utilizó **HTTP/1.1 asíncrono** sobre dos formatos de intercambio según el proveedor:
- **REST/JSON** para los proveedores A y C (y para la API expuesta por el microservicio).
- **HTTP/XML** para el proveedor B, simulando la convivencia habitual en banca con sistemas legacy o integraciones tipo SOAP/XML.

---

## 5. Estrategia de caché

### ¿Implementó caché?

Sí. Se implementó bajo el patrón **Cache-Aside** con un adaptador en memoria (`MemoryCacheAdapter`) que implementa `CachePort`, utilizando reloj monotónico (`time.monotonic()`), límite de capacidad con política LRU (1024 entradas por defecto), bloqueo por clave (`asyncio.Lock`) para evitar *cache stampede* y métricas consultables en `/api/v1/cache/stats` junto con los headers de diagnóstico `X-Cache` (`HIT`/`MISS`), `X-Cache-TTL` y `X-Cache-Backend`.

### ¿Dónde?

En la **capa de aplicación** (`AvailabilityService` y `BranchDirectoryService`), consumiendo siempre la abstracción `CachePort`. Colocar la caché en aplicación —y no en el router ni dentro de cada adaptador HTTP— permite cachear el resultado consolidado de negocio y cambiar el motor (por ejemplo, de memoria local a Redis) sin modificar la lógica de los casos de uso.

### ¿Cómo definió expiración?

La expiración se definió con **TTL diferenciado según la volatilidad de cada dato**:

- **Catálogo de agencias habilitadas (`600 segundos` / 10 minutos)**: la información de agencias, ubicaciones y servicios habilitados cambia con baja frecuencia, por lo que tolera un TTL más largo con alta tasa de aciertos.
- **Disponibilidad de horarios (`45 segundos`)**: los cupos de atención comercial son altamente volátiles; un TTL corto reduce la carga sobre los proveedores externos sin mostrar información demasiado desactualizada.
- **Exclusión de respuestas degradadas (`TTL = 0`)**: cuando la respuesta de disponibilidad es `PARTIAL` (porque al menos un proveedor falló), **no se almacena en caché**. De esta manera se evita "envenenar" la caché con disponibilidad incompleta y el servicio recupera los slots faltantes tan pronto el proveedor vuelve a estar operativo.

---

## 6. Seguridad

### Validaciones implementadas

- **Validación estricta de contratos con Pydantic v2 (`extra="forbid"`)**: rechaza campos no contemplados y valida formatos y tipos antes de ejecutar la lógica de negocio.
- **Validaciones de dominio y negocio**: validación de enums (`ACCOUNT_OPENING`, `CREDITS`, `INVESTMENTS`, regiones del Ecuador), verificación de existencia y estado habilitado de la agencia (devolviendo `404` si no existe o está deshabilitada) y restricción de rango de fechas (no se permiten fechas pasadas ni superiores a un horizonte máximo de 90 días, devolviendo `422`).
- **Normalización de filtros**: limpieza de espacios y comparación insensible a mayúsculas en filtros geográficos.

### Mitigaciones aplicadas

- **Autenticación mediante `X-API-Key`**: validada en dependencia dedicada usando comparación en tiempo constante (`hmac.compare_digest`) para evitar ataques de temporización; ante claves ausentes o inválidas se responde `401` sin revelar claves configuradas.
- **Rate Limiting por cliente**: middleware de ventana deslizante (`60 peticiones por minuto`) que responde `429 Too Many Requests` con encabezado `Retry-After`, protegiendo tanto al microservicio como a los proveedores externos frente a abuso o picos de tráfico (manteniendo excluidos los probes `/health/*`).
- **Protección contra XXE en XML**: el adaptador del Proveedor B utiliza obligatoriamente `defusedxml` con bloqueo explícito de DTDs, entidades y referencias externas (`forbid_dtd`, `forbid_entities`, `forbid_external`), mitigando vulnerabilidades de expansión de entidades XML (*Billion Laughs* / XXE).
- **Cabeceras de seguridad HTTP**: inyección sistemática de `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` y `Cache-Control: no-store`.
- **Sanitización de errores y logs**: todos los errores se devuelven en formato RFC 7807 sin stacktraces, credenciales ni URLs internas de proveedores; los logs estructurados JSON (`structlog`) redactan encabezados sensibles como `X-API-Key` o `Authorization`.

---

## 7. Decisiones que volvería a tomar distinto

Para una siguiente versión orientada a producción en un entorno bancario de alta concurrencia, aplicaría las siguientes mejoras:

1. **Caché y Rate Limiting distribuidos con Redis**: actualmente tanto la caché como el limitador de tasa viven en memoria local del proceso. En un despliegue con múltiples réplicas en Kubernetes, cada pod tendría su propia vista del estado. Al tener la caché detrás de `CachePort`, migraría a un `RedisCacheAdapter` (y rate limiting con script Lua / sliding window en Redis) para compartir estado entre instancias sin tocar la capa de aplicación.
2. **Autenticación federada con OAuth2 / OIDC (JWT + JWKS)**: reemplazaría la validación de `X-API-Key` estática por tokens JWT emitidos por un proveedor de identidad corporativo (validadas contra JWKS y complementadas por el API Gateway), habilitando rotación automática de credenciales, expiración corta y autorización por scopes.
3. **Observabilidad completa con OpenTelemetry y métricas Prometheus**: aunque ya contamos con logs JSON y `X-Correlation-ID`, en una v2 instrumentaría trazas distribuidas (OpenTelemetry) hacia cada proveedor externo y métricas de latencia por percentil (`p95`/`p99`), tasa de errores y transiciones de cada Circuit Breaker para definir SLOs y alertas tempranas.
4. **Persistencia relacional con invalidación orientada a eventos para el catálogo de agencias**: reemplazaría el repositorio en memoria de agencias por PostgreSQL (con migraciones) y combinaría el TTL de caché con invalidación por eventos cuando una agencia cambie de horario o se deshabilite operativamente.
