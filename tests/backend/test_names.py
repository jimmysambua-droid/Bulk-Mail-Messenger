"""Taking the name to greet someone by from a full name."""

import pytest

from app.utils.names import first_name


@pytest.mark.parametrize(
    ("full_name", "expected"),
    [
        ("Rubén Quiroga", "Rubén"),
        ("Esteban Salas V.", "Esteban"),
        ("Pablo Guimarães", "Pablo"),
        ("Rubén", "Rubén"),
        ("  Zofia   Kamińska ", "Zofia"),
        ("Liam O'Connor", "Liam"),
        ("Jean-Pierre Dupont", "Jean-Pierre"),
        ("D'Angelo Russell", "D'Angelo"),
        # Double names stay together, with or without accents.
        ("Juan Carlos Medina Ríos", "Juan Carlos"),
        ("Juan Carlos", "Juan Carlos"),
        ("Jose Luis Pérez", "Jose Luis"),
        ("María José Rodríguez", "María José"),
        ("João Paulo da Silva", "João Paulo"),
        ("María del Carmen López", "María del Carmen"),
        ("María de los Ángeles Ruiz Soto", "María de los Ángeles"),
        ("Ma. Fernanda López", "Ma. Fernanda"),
        # A surname is never taken for a second name.
        ("Juan Medina Ríos", "Juan"),
        ("María López García", "María"),
        ("Juan Martín", "Juan"),
        ("Juan Martín Pérez", "Juan Martín"),
        ("José de la Cruz", "José"),
        # Capitals, titles, surname first, nicknames and additions.
        ("JUAN CARLOS MEDINA", "Juan Carlos"),
        ("maría del carmen lópez", "María del Carmen"),
        ("JC Medina", "JC"),
        ("Ing. Rubén Quiroga", "Rubén"),
        ("Dra. Ana María Soto", "Ana María"),
        ("Medina Ríos, Juan Carlos", "Juan Carlos"),
        ("Quiroga, Rubén", "Rubén"),
        ("López, Ma. Fernanda", "Ma. Fernanda"),
        ("Juan Medina, PhD", "Juan"),
        ("Juan Medina, DevOps Engineer", "Juan"),
        ("Rubén (Lito) Quiroga", "Rubén"),
        ("🚀 Rubén Quiroga | Senior DevOps", "Rubén"),
        ("Rubén Quiroga - AWS", "Rubén"),
        ("J. Carlos Medina", "Carlos"),
        # Better nothing than a wrong name.
        ("J. Medina", ""),
        ("J.C. Medina", ""),
        ("Medina Rios, Xyz", ""),
        ("ruben@example.com", ""),
        ("12345", ""),
        ("", ""),
    ],
)
def test_first_names(full_name, expected):
    assert first_name(full_name) == expected


def test_decomposed_accents():
    assert first_name("Jose\u0301 Luis Pe\u0301rez") == "José Luis"
