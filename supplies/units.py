from decimal import Decimal

UNIT_GROUPS = {
    "weight": {"g": Decimal("1"), "kg": Decimal("1000")},
    "volume": {"ml": Decimal("1"), "l": Decimal("1000")},
    "length": {"cm": Decimal("1"), "m": Decimal("100"), "yd": Decimal("91.44")},
}

ALIASES = {
    "gram": "g", "grams": "g", "gr": "g",
    "kilogram": "kg", "kilograms": "kg", "kgs": "kg", "kilo": "kg", "kilos": "kg",
    "milliliter": "ml", "milliliters": "ml", "millilitre": "ml", "millilitres": "ml",
    "liter": "l", "liters": "l", "litre": "l", "litres": "l", "ltr": "l",
    "centimeter": "cm", "centimeters": "cm", "centimetre": "cm", "centimetres": "cm",
    "meter": "m", "meters": "m", "metre": "m", "metres": "m",
    "yard": "yd", "yards": "yd", "yds": "yd",
    "piece": "pcs", "pieces": "pcs", "pc": "pcs",
}

CONVERTIBLE_UNITS = [unit for group in UNIT_GROUPS.values() for unit in group]
UNIT_SUGGESTIONS = CONVERTIBLE_UNITS + ["pcs", "sheet", "roll", "spool", "skein"]


def normalize_unit(unit):
    unit = " ".join((unit or "").split()).lower()
    return ALIASES.get(unit, unit)


def _group(unit):
    for name, factors in UNIT_GROUPS.items():
        if unit in factors:
            return name
    return None


def can_convert(from_unit, to_unit):
    from_unit, to_unit = normalize_unit(from_unit), normalize_unit(to_unit)
    if from_unit == to_unit:
        return True
    group = _group(from_unit)
    return group is not None and group == _group(to_unit)


def convert(quantity, from_unit, to_unit):
    from_unit, to_unit = normalize_unit(from_unit), normalize_unit(to_unit)
    if from_unit == to_unit:
        return quantity
    if not can_convert(from_unit, to_unit):
        raise ValueError(f"Cannot convert {from_unit} to {to_unit}.")
    factors = UNIT_GROUPS[_group(from_unit)]
    return quantity * factors[from_unit] / factors[to_unit]


def compatible_units(unit):
    unit = normalize_unit(unit)
    group = _group(unit)
    return list(UNIT_GROUPS[group]) if group else [unit]