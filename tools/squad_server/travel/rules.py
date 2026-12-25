"""What the owner of a world may choose about the game itself, "rules" in world.json. What is left out
stays as games/gamma/s3_rules_mcm.script has it."""
from .common import require


def is_choice(value):
    return value is True or value is False or value == "player"  # and not 1


def is_number(value):
    return type(value) in (int, float) and 0 <= value <= 100000


def is_term(value):
    return value is False or is_number(value) and value > 0


def is_span(value):
    return value is False or isinstance(value, list) and len(value) == 2 and all(map(is_number, value)) and value[0] <= value[1]


RULES = {
    "healing": (is_choice, 'true, false or "player"'),
    "armour_repair": (is_choice, 'true, false or "player"'),
    "loot_back_minutes": (is_span, "false or two numbers, like [30, 60]"),
    "stash_hours": (is_number, "a number of hours"),
    "stash_days": (is_term, "false or a number of days"),
}


def for_map(config):
    """The file for the scripts of a map. A mistake in world.json is an error with its name."""
    given = config.get("rules", {})
    require(isinstance(given, dict), "rules in world.json are names with values")
    lines = []
    for name, value in given.items():
        require(name in RULES, f"world.json has an unknown rule: {name}")
        fits, wanted = RULES[name]
        require(fits(value), f"{name} in world.json is {wanted}")
        if name == "loot_back_minutes":
            first, last = value or (-1, -1)
            lines += f"loot_back_from {first}", f"loot_back_to {last}"
        elif name == "stash_days":
            lines.append(f"stash_days {value or -1}")
        else:
            lines.append(f"{name} {str(value).lower()}")
    return "".join(line + "\n" for line in lines).encode("ascii")
