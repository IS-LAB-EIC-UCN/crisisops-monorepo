"""Errores de dominio del módulo de recursos.

Cada error indica el código HTTP con que se responde, para que el router no
tenga que decidirlo caso a caso.
"""

from crisisops.core.exceptions import DomainError


class RecursoNoEncontrado(DomainError):
    status_code = 404


class EstadoInicialInvalido(DomainError):
    status_code = 400


class PatenteDuplicada(DomainError):
    status_code = 409


class TransicionNoPermitida(DomainError):
    status_code = 409
