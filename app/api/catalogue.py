"""Endpoints for finding food."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import Customer, SessionDep
from app.schemas.catalogue import Menu, SearchFilters, SearchResult
from app.services import catalogue

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


@router.get("")
def search_restaurants(
    filters: Annotated[SearchFilters, Query()], customer: Customer, session: SessionDep
) -> SearchResult:
    """Find restaurants with dishes you can have. Your city, diet and allergens always apply."""
    return catalogue.search(session, customer.profile, filters)


@router.get("/{restaurant_id}/menu")
def read_menu(restaurant_id: str, customer: Customer, session: SessionDep) -> Menu:
    """Show a full menu, marking what you cannot have and why."""
    return catalogue.get_menu(session, customer.profile, restaurant_id)
