from django import template

register = template.Library()


@register.filter
def get_item(mapping, key):
    """Dictionary lookup usable in templates: {{ dict|get_item:key }}"""
    if isinstance(mapping, dict):
        return mapping.get(key)
    return None


@register.filter
def program_label(code):
    """Program code -> display number ('P1' -> '1')."""
    code = str(code or '')
    return code[1:] if code.startswith('P') else code
