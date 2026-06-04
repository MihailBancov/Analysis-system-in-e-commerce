import psycopg2
import json
conn = psycopg2.connect("postgresql://parser_user:parser_pass@localhost:5432/parser_db")
cur = conn.cursor()
cur.execute("""
WITH filtered AS (SELECT * FROM listings), grouped AS (SELECT title, MAX(listing_id) as listing_id, 'merged' as source, MAX(last_updated_at) as last_updated_at, jsonb_build_object('price', MIN(CASE WHEN (data_json->>'price') ~ '^[0-9]+(\.[0-9]+)?$' THEN (data_json->>'price')::numeric ELSE NULL END), 'currency', MAX(data_json->>'currency'), 'brand', MAX(data_json->>'brand'), 'category', MAX(data_json->>'category'), 'imageUrl', MAX(data_json->>'imageUrl')) || jsonb_build_object('sourceMetadata', jsonb_build_object('marketplaceUrls', (SELECT jsonb_object_agg(key, value) FROM (SELECT d.key, d.value FROM unnest(array_agg(data_json)) AS j, jsonb_each_text(j->'sourceMetadata'->'marketplaceUrls') as d(key, value) WHERE d.value IS NOT NULL AND d.value <> '') sub))) as data_json FROM filtered GROUP BY title) SELECT title, data_json FROM grouped LIMIT 2;
""")
for row in cur.fetchall():
    print(row[0])
    print(json.dumps(row[1]))
