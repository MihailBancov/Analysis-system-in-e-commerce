import psycopg
from app.config import settings

def main():
    conn = psycopg.connect(settings.parser_database_url)
    try:
        conn.execute("INSERT INTO users (email, password_hash) VALUES ('test_notify@user.com', 'foo') ON CONFLICT DO NOTHING")
        conn.commit()
    except Exception as e:
        print(f"Error 1: {e}")
        conn.rollback()

    uid = conn.execute("SELECT id FROM users WHERE email='test_notify@user.com'").fetchone()[0]
    lid = conn.execute("SELECT listing_id FROM listings LIMIT 1").fetchone()[0]

    print(f"User: {uid}, Listing: {lid}")

    conn.execute(
        "INSERT INTO favorites (user_id, listing_id, target_price, status) "
        "VALUES (%s, %s, 999999, 'active') "
        "ON CONFLICT(user_id, listing_id) DO UPDATE SET target_price=999999, status='active'",
        (uid, lid)
    )
    conn.commit()
    print("Inserted dummy active favorite for 999999")

if __name__ == "__main__":
    main()
