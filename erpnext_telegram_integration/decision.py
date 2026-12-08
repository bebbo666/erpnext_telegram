"""Fail-closed notification predicates on recipient-visible scalar fields."""
import ast

class UnsafeCondition(ValueError):
    pass

_ALLOWED = (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp,
            ast.Not, ast.USub, ast.UAdd, ast.Compare, ast.Eq, ast.NotEq,
            ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.Is,
            ast.IsNot, ast.Constant, ast.List, ast.Tuple, ast.Load,
            ast.Attribute, ast.Name)

def condition_fields(source):
    tree = ast.parse(source or "True", mode="eval")
    fields = set()
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED):
            raise UnsafeCondition("Unsupported Telegram condition")
        if isinstance(node, ast.Name) and node.id != "doc":
            raise UnsafeCondition("Unknown condition variable")
        if isinstance(node, ast.Attribute):
            if not isinstance(node.value, ast.Name) or node.value.id != "doc" or node.attr.startswith("_"):
                raise UnsafeCondition("Only direct document fields are supported")
            fields.add(node.attr)
    # Reject bare doc, including comparisons against the entire mapping.
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and not isinstance(parents.get(node), ast.Attribute):
            raise UnsafeCondition("Bare document is not supported")
    return tree, fields

class _Fields(ast.NodeTransformer):
    def visit_Attribute(self, node):
        return ast.copy_location(ast.Subscript(value=ast.Name(id="doc", ctx=ast.Load()), slice=ast.Constant(node.attr), ctx=ast.Load()), node)

def condition_matches(source, visible):
    try:
        tree, fields = condition_fields(source)
        if not fields.issubset(visible) or any(isinstance(visible[k], (dict, list, tuple)) for k in fields):
            return False
        tree = ast.fix_missing_locations(_Fields().visit(tree))
        return bool(eval(compile(tree, "<telegram-condition>", "eval"), {"__builtins__": {}}, {"doc": visible}))
    except (SyntaxError, ValueError, TypeError, KeyError, ArithmeticError):
        return False

def event_visible(alert, visible):
    field = {"Value Change": alert.get("value_changed"), "Days Before": alert.get("date_changed"), "Days After": alert.get("date_changed")}.get(alert.event)
    if alert.event in ("Value Change", "Days Before", "Days After"):
        return bool(field and field in visible)
    return True

def dynamic_visible(fields, recipient, visible):
    for spec in fields:
        key = spec.get("fieldname")
        if not key or key not in visible:
            continue
        party = spec.get("field_options")
        if not party:
            discriminator = spec.get("field_get_value")
            if not discriminator or discriminator not in visible:
                continue
            party = visible[discriminator]
        if party == recipient.party and visible[key] == recipient.telegram_user:
            return True
    return False
