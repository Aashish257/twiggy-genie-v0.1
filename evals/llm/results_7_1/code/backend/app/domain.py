"""Fixed vocabularies shared by dataset validation and the database constraints."""

CITIES = ("Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune")
VEG_TYPES = ("veg", "egg", "nonveg")
DIETS = ("veg", "jain", "eggetarian", "nonveg")
ALLERGENS = ("dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut")
# Stands for an allergy that the user mentioned without saying what it is to
UNNAMED_ALLERGY = "an unnamed allergy"
ORDER_STATUSES = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
)
