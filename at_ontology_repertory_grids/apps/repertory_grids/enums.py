RELATION_ROLE_AGREGATION = "agregation"
RELATION_ROLE_ASSOCIATION = "association"
RELATION_ROLE_WEAK = "weak"

RELATION_ROLES = (
    RELATION_ROLE_AGREGATION,
    RELATION_ROLE_ASSOCIATION,
    RELATION_ROLE_WEAK,
)

ROLE_TO_TYPE_SETTING_KEY = {
    RELATION_ROLE_AGREGATION: "agregation_relationship_type_name",
    RELATION_ROLE_ASSOCIATION: "association_relationship_type_name",
    RELATION_ROLE_WEAK: "weak_relationship_type_name",
}

DEFAULT_INTERVALS = [
    {"min": 0.0, "max": 30.0, "relationship_role": RELATION_ROLE_AGREGATION},
    {"min": 30.0, "max": 45.0, "relationship_role": RELATION_ROLE_ASSOCIATION},
    {"min": 45.0, "max": 100.0, "relationship_role": RELATION_ROLE_WEAK},
]
