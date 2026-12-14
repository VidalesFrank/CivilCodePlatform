"""Límites axiales de pilas, NSR-10 C.15.11.3."""

import pytest


@pytest.mark.parametrize("company, esperado", [
    ({}, (0.25, 0.33, 0.35, 0.35)),                                    # NSR-10 C.15.11.3 (C.15-2 a C.15-5)
    ({"pier_axial_coefs": None}, (0.25, 0.33, 0.35, 0.35)),            # no se puede desactivar
    ({"pier_axial_coefs": (0.20, 0.40, 0.30, 0.50)}, (0.20, 0.33, 0.30, 0.35)),  # solo más estricto
])
def test_coeficientes_axiales_son_normativos(company, esperado):
    """Los límites de C.15.11.3 son normativos: la empresa solo puede reducirlos."""
    from engine.design.pier.axial import company_coefs
    assert company_coefs(company) == pytest.approx(esperado)
