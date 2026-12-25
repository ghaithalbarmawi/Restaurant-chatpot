"""SQLModel tables."""

from app.models.customer import Customer, CustomerOrder
from app.models.documents import DocumentChunk, SourceDocument
from app.models.menu import (
    Addon,
    AllergenGuide,
    Branch,
    BranchMenu,
    BranchStock,
    Category,
    Deal,
    DealItem,
    Ingredient,
    InventoryLink,
    ItemAddon,
    ItemAlias,
    MenuItem,
    Recipe,
    ServiceRule,
    StockMovement,
    Supplier,
    Variant,
)

__all__ = [
    "Category",
    "AllergenGuide",
    "ServiceRule",
    "Deal",
    "MenuItem",
    "Variant",
    "ItemAlias",
    "BranchMenu",
    "InventoryLink",
    "Addon",
    "ItemAddon",
    "DealItem",
    "Supplier",
    "Branch",
    "Ingredient",
    "BranchStock",
    "Recipe",
    "StockMovement",
    "SourceDocument",
    "DocumentChunk",
    "Customer",
    "CustomerOrder",
]
