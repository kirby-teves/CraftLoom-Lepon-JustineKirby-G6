def normalize_name(value):
    return " ".join(value.split())


def parse_id(value):
    if value and value.isascii() and value.isdigit() and len(value) <= 9:
        return int(value)
    return None