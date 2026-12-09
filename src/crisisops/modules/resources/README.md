# Grupo B — Recursos y equipamiento

Este directorio es propiedad del **Grupo B**.

Estructura recomendada:

- `router.py`: recepción HTTP y traducción de errores.
- `service.py`: casos de uso y reglas de negocio.
- `repository.py`: persistencia.
- `models.py`: modelos ORM del dominio.
- `schemas.py`: contratos Pydantic.
- `exceptions.py`: errores de dominio, cada uno con su código HTTP.

No se debe implementar lógica de negocio de otros módulos aquí. La integración
se realiza mediante contratos explícitos.

## Cambios de estado

Los cambios de estado permitidos están en `TRANSICIONES` (`service.py`): para cada
acción, desde qué estados se puede hacer y a cuál lleva. Un cambio no permitido
responde 409 y no modifica el recurso.
