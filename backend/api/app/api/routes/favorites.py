from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from typing import Any, List, Optional
from app.db import get_db_connection
from app.api.routes.auth import get_current_user
from app.api.routes.products import _row_to_product

router = APIRouter(prefix="/favorites", tags=["favorites"])

class FavoriteCreate(BaseModel):
    listing_id: str
    target_price: Optional[float] = None

class FavoriteUpdate(BaseModel):
    target_price: Optional[float] = None
    status: Optional[str] = None # e.g. "active", "archived", "resolved"

def init_favorites_db(conn):
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS favorites (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL,
                listing_id VARCHAR(255) NOT NULL,
                target_price NUMERIC,
                status VARCHAR(50) DEFAULT 'active',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, listing_id)
            )
        """)
    conn.commit()

@router.post("")
def add_favorite(
    fav: FavoriteCreate,
    current_user: dict = Depends(get_current_user),
    conn = Depends(get_db_connection)
):
    init_favorites_db(conn)
    with conn.cursor() as cur:
        # Check if listing exists
        cur.execute("SELECT 1 FROM listings WHERE listing_id = %s", (fav.listing_id,))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Listing not found")
            
        try:
            cur.execute("""
                INSERT INTO favorites (user_id, listing_id, target_price, status)
                VALUES (%s, %s, %s, 'active')
                ON CONFLICT (user_id, listing_id) DO UPDATE SET 
                    target_price = EXCLUDED.target_price,
                    status = 'active'
                RETURNING id
            """, (current_user["id"], fav.listing_id, fav.target_price))
            fav_id = cur.fetchone()["id"]
            conn.commit()
            return {"id": fav_id, "listing_id": fav.listing_id, "target_price": fav.target_price, "status": "active"}
        except Exception as e:
            conn.rollback()
            raise HTTPException(status_code=500, detail=str(e))

@router.get("")
def get_favorites(
    current_user: dict = Depends(get_current_user),
    conn = Depends(get_db_connection)
):
    init_favorites_db(conn)
    with conn.cursor() as cur:
        # Get favorites joined with current listing data to check prices
        cur.execute("""
            SELECT f.id, f.listing_id, f.target_price, f.status, 
                   l.source, l.title, l.data_json, l.last_updated_at
            FROM favorites f
            JOIN listings l ON f.listing_id = l.listing_id
            WHERE f.user_id = %s AND f.status != 'archived'
            ORDER BY f.created_at DESC
        """, (current_user["id"],))
        rows = cur.fetchall()
        
    favorites = []
    alerts = []
    
    for row in rows:
        product_data = _row_to_product(row)
        current_price = product_data.get("price")
        target_price = row["target_price"]
        
        fav_item = {
            "id": row["id"],
            "target_price": target_price,
            "status": row["status"],
            "product": product_data
        }
        favorites.append(fav_item)
        
        # Check alert condition
        # We allow active, triggered and notified to be shown visually as alerts, but we'll stop alerting actively if archived or if the price rises.
        if target_price and current_price and float(current_price) <= float(target_price):
            if row["status"] in ("active", "triggered", "notified"):
                alerts.append({
                    "favorite_id": row["id"],
                    "listing_id": row["listing_id"],
                    "title": row["title"],
                    "current_price": current_price,
                    "target_price": target_price,
                    "message": f"Цена на {row['title']} достигла или упала ниже {target_price}!"
                })
                
            if row["status"] == "active":
                # Automatically update status to triggered in background so web shows it
                # The background emailNotifier will also pick it up and update it to 'notified'
                with conn.cursor() as up_cur:
                    up_cur.execute("UPDATE favorites SET status = 'triggered' WHERE id = %s", (row["id"],))
                conn.commit()
                fav_item["status"] = "triggered"
            
    return {"favorites": favorites, "alerts": alerts}

@router.delete("/{fav_id}")
def remove_favorite(
    fav_id: int,
    current_user: dict = Depends(get_current_user),
    conn = Depends(get_db_connection)
):
    init_favorites_db(conn)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM favorites WHERE id = %s AND user_id = %s RETURNING id", (fav_id, current_user["id"]))
        if not cur.fetchone():
            raise HTTPException(status_code=404, detail="Favorite not found")
        conn.commit()
    return {"message": "Favorite removed"}
