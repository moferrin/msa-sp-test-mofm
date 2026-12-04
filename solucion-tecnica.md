Solución Implementada

1. Diseño BIAN

¿Qué Service Domain seleccionarías para esta solución?
Branch Location Operations, apoyado de forma referencial en Branch Location Management y Location Data Management para el directorio de agencias.

¿Por qué?
Porque el objetivo principal es consultar en tiempo real la disponibilidad operativa de atención en agencias físicas, responsabilidad directa de Branch Location Operations. El catálogo y los filtros geográficos se apoyan en Location Data Management sin acoplar el servicio al core transaccional.

2. Arquitectura

Arquitectura utilizada:
Arquitectura Hexagonal (Ports and Adapters) en Python con FastAPI y contratos OpenAPI 3.1 (Contract-First). El dominio usa solo librería estándar, los puertos usan typing.Protocol y los tres proveedores simulados corren fuera del núcleo como servicios HTTP locales independientes.

Justificación:
El mayor punto de cambio está en los tres proveedores externos con formatos y fallos distintos. Hexagonal aísla el negocio de FastAPI y de los contratos externos, facilita los tests unitarios y permite cambiar adaptadores sin tocar los casos de uso.

3. Patrones de diseño

Patrones implementados:
Ports and Adapters, Anti-Corruption Layer, Scatter-Gather, Cache-Aside con Singleflight, Circuit Breaker con Timeout y Retry, Inyección de Dependencias y RFC 7807.

Justificación:
Cubren el desacoplamiento, la integración paralela heterogénea, la eficiencia de consultas y la tolerancia a fallos.

¿Qué problema resolvió cada patrón?
Ports and Adapters desacopló el dominio del framework y los clientes externos. Anti-Corruption Layer tradujo los formatos JSON y XML propietarios al modelo canónico. Scatter-Gather consultó los tres proveedores en paralelo y permitió degradación parcial si alguno falla. Cache-Aside con Singleflight redujo llamadas repetitivas y evitó cache stampede. Circuit Breaker, Timeout y Retry aislaron proveedores lentos o inestables. La inyección de dependencias ordenó el ciclo de vida de recursos y RFC 7807 estandarizó los errores sin filtrar detalles internos.

4. Estrategia de integración

¿Cómo se conectó a los proveedores externos?
Con un cliente httpx.AsyncClient compartido y tres adaptadores independientes hacia los simuladores locales (puertos 8001, 8002 y 8003). Cada adaptador aplica timeouts, reintentos con backoff exponencial solo en errores transitorios o 5xx, Circuit Breaker individual y propagación de X-Correlation-ID, degradando de forma parcial si uno o dos fallan y retornando 503 solo si caen los tres.

¿Qué protocolo utilizó?
HTTP/1.1 asíncrono con REST/JSON para los proveedores A y C (y la API pública) y HTTP/XML para el proveedor B.

5. Estrategia de caché

¿Implementó caché?
Sí, Cache-Aside en memoria con reloj monotónico, límite LRU, bloqueo por clave (singleflight) y métricas de aciertos.

¿Dónde?
En la capa de aplicación detrás de CachePort, cacheando resultados consolidados de negocio para poder migrar a Redis sin tocar los casos de uso.

¿Cómo definió expiración?
Con TTL diferenciado: 600 segundos para el catálogo de agencias (baja volatilidad) y 45 segundos para disponibilidad completa (alta volatilidad). Las respuestas parciales no se cachean para reflejar de inmediato cuando un proveedor se recupera.

6. Seguridad

Validaciones implementadas:
Validación estricta con Pydantic v2 rechazando campos extra, enums de servicio y región, verificación de agencia habilitada y rango válido de fechas (sin fechas pasadas y máximo 90 días).

Mitigaciones aplicadas:
Autenticación con X-API-Key comparada en tiempo constante, rate limiting de 60 peticiones por minuto con respuesta 429, parseo XML seguro con defusedxml contra XXE, cabeceras defensivas HTTP, errores RFC 7807 sanitizados y logs JSON sin secretos.

7. Decisiones que volvería a tomar distinto

Indique al menos dos mejoras que aplicaría en una siguiente versión.
Primero, migrar la caché y el rate limiting a Redis distribuido para soportar múltiples réplicas compartiendo estado. Segundo, reemplazar X-API-Key por OAuth2/OIDC con tokens JWT validados contra JWKS y sumar observabilidad distribuida con OpenTelemetry junto con PostgreSQL para el catálogo de agencias.
