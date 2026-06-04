import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import asyncio
from app.db import get_db_connection
from app.api.routes.products import _row_to_product
import os
import logging

logger = logging.getLogger(__name__)

SMTP_HOST = os.getenv("SMTP_HOST")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASS = os.getenv("SMTP_PASS")
SMTP_FROM = os.getenv("SMTP_FROM", SMTP_USER or "noreply@price-aggregator.local")

def send_email(to_email: str, subject: str, body: str):
    if not SMTP_HOST or not SMTP_USER or not SMTP_PASS:
        logger.warning(f"[MOCK EMAIL] To: {to_email} | Subject: {subject}\n{body}")
        return
        
    msg = MIMEMultipart()
    msg['From'] = SMTP_FROM
    msg['To'] = to_email
    msg['Subject'] = subject
    msg.attach(MIMEText(body, 'html'))
    
    try:
        server = smtplib.SMTP(SMTP_HOST, SMTP_PORT)
        server.starttls()
        server.login(SMTP_USER, SMTP_PASS)
        server.send_message(msg)
        server.quit()
        logger.info(f"Email sent to {to_email}")
    except Exception as e:
        logger.error(f"Failed to send email to {to_email}: {e}")

async def check_alerts_loop():
    logger.info("Starting background email notifier loop...")
    while True:
        try:
            # We must create a new connection for background tasks
            # since get_db_connection is a generator using yield
            # We'll use psycopg directly to avoid generator issues
            import psycopg
            from app.config import settings
            from psycopg.rows import dict_row
            
            conn = psycopg.connect(settings.parser_database_url, row_factory=dict_row)
            with conn.cursor() as cur:
                # get all active alerts and their user emails
                cur.execute("""
                    SELECT f.id, f.listing_id, f.target_price, f.status, 
                           l.source, l.title, l.data_json, l.last_updated_at,
                           u.email
                    FROM favorites f
                    JOIN listings l ON f.listing_id = l.listing_id
                    JOIN users u ON f.user_id = u.id
                    WHERE f.status IN ('active', 'triggered')
                """)
                rows = cur.fetchall()
                
                alerts_to_send = []
                for row in rows:
                    product_data = _row_to_product(row)
                    current_price = product_data.get("price")
                    target_price = row["target_price"]
                    
                    if target_price and current_price and float(current_price) <= float(target_price):
                        # Fallback for URL logic
                        map_urls = product_data.get("sourceMetadata", {}).get("marketplaceUrls", {})
                        source = row["source"]
                        url = map_urls.get(source) or product_data.get("url") or "#"
                        
                        currency = product_data.get("currency", "")
                        
                        alerts_to_send.append({
                            "fav_id": row["id"],
                            "email": row["email"],
                            "title": row["title"],
                            "current_price": f"{current_price} {currency}",
                            "target_price": f"{target_price} {currency}",
                            "url": url,
                            "source": source
                        })
                        
                for alert in alerts_to_send:
                    # send email
                    subject = f"Уведомление о снижении цены: {alert['title']}"
                    body = f"<p>Отличные новости! Цена на товар <b>{alert['title']}</b> упала до <b>{alert['current_price']}</b>. Ваша целевая цена была: <b>{alert['target_price']}</b>.</p>"
                    body += f"<p>Магазин: {alert['source']}</p>"
                    body += f"<p><a href='{alert['url']}'>Посмотреть товар на сайте магазина</a></p>"
                    
                    send_email(alert['email'], subject, body)
                    
                    # Update status to 'notified'
                    cur.execute("UPDATE favorites SET status = 'notified' WHERE id = %s", (alert["fav_id"],))
                    
                conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Error checking alerts: {e}")
            
        await asyncio.sleep(60) # Check every 1 minute for faster testing
