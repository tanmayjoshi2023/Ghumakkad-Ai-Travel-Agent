import re

_LOCAL_PART = re.compile(r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~.-]+\Z")
_DOMAIN_LABEL = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z')


def is_valid_email_address(value: str) -> bool:
    address = value.strip()
    if not address or len(address) > 254 or address.count('@') != 1:
        return False

    local_part, domain = address.rsplit('@', 1)
    if (
        not local_part
        or len(local_part) > 64
        or local_part.startswith('.')
        or local_part.endswith('.')
        or '..' in local_part
        or not _LOCAL_PART.fullmatch(local_part)
    ):
        return False

    labels = domain.split('.')
    return (
        len(labels) >= 2
        and all(_DOMAIN_LABEL.fullmatch(label) for label in labels)
        and len(labels[-1]) >= 2
    )
