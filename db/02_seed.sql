BEGIN;

-- 4 حسابات للأدوار الأساسية (للتجربة والدخول السريع)
INSERT INTO users (username, email, password_hash, role, active)
VALUES
    ('admin_demo', 'admin@sec.lab', 'pbkdf2_sha256$600000$demo$adminhash', 'ADMIN', TRUE),
    ('auditor_demo', 'auditor@sec.lab', 'pbkdf2_sha256$600000$demo$auditorhash', 'AUDITOR', TRUE),
    ('vendor_demo', 'vendor@sec.lab', 'pbkdf2_sha256$600000$demo$vendorhash', 'VENDOR', TRUE),
    ('customer_demo', 'customer@sec.lab', 'pbkdf2_sha256$600000$demo$customerhash', 'CUSTOMER', TRUE)
ON CONFLICT (email) DO NOTHING;

-- 100 عميل إضافي (إجمالي العملاء أكبر من 100)
INSERT INTO users (username, email, password_hash, role, active)
SELECT
    'cust_' || g,
    'cust' || g || '@uni.edu.jo',
    'pbkdf2_sha256$600000$seed$hash_' || g,
    'CUSTOMER',
    TRUE
FROM generate_series(1, 100) AS g
ON CONFLICT (email) DO NOTHING;

-- 10 مستخدمين للبائعين + 10 بائعين في جدول vendors
INSERT INTO users (username, email, password_hash, role, active)
SELECT
    'vend_user_' || g,
    'vendor' || g || '@uni.edu.jo',
    'pbkdf2_sha256$600000$seed$vhash_' || g,
    'VENDOR',
    TRUE
FROM generate_series(1, 10) AS g
ON CONFLICT (email) DO NOTHING;

INSERT INTO vendors (user_id, shop_name, status)
SELECT
    u.user_id,
    'UniShop ' || row_number() OVER (ORDER BY u.user_id),
    'APPROVED'
FROM users u
WHERE u.role = 'VENDOR'
LIMIT 10
ON CONFLICT (shop_name) DO NOTHING;

-- 200 منتج موزعة على البائعين المعتمدين
INSERT INTO products (vendor_id, title, description, price, stock, image_url)
SELECT
    (SELECT vendor_id FROM vendors ORDER BY vendor_id OFFSET ((g - 1) % (SELECT GREATEST(COUNT(*), 1) FROM vendors)) LIMIT 1),
    'Item #' || g,
    'University store item number ' || g,
    ROUND(((g % 50) + 5)::numeric, 2),
    20 + (g % 30),
    'https://example.edu.jo/items/item_' || g || '.png'
FROM generate_series(1, 200) AS g;

-- 10 كوبونات
INSERT INTO coupons (code, percent_off, max_uses, used_count, expires_at)
SELECT
    'UNISAVE' || g,
    ROUND(((g % 25) + 5)::numeric, 2),
    50,
    g % 10,
    CURRENT_TIMESTAMP + INTERVAL '30 days'
FROM generate_series(1, 10) AS g
ON CONFLICT (code) DO NOTHING;

-- 300 طلب
INSERT INTO orders (customer_id, status, total)
SELECT
    (SELECT user_id FROM users WHERE role = 'CUSTOMER' ORDER BY user_id OFFSET ((g - 1) % GREATEST((SELECT COUNT(*) FROM users WHERE role = 'CUSTOMER'), 1)) LIMIT 1),
    CASE (g % 4)
        WHEN 0 THEN 'PAID'
        WHEN 1 THEN 'PENDING_PAYMENT'
        WHEN 2 THEN 'SHIPPED'
        ELSE 'CREATED'
    END,
    ROUND(((g % 80) + 10)::numeric, 2)
FROM generate_series(1, 300) AS g;

-- 400 تقييم على المنتجات
INSERT INTO reviews (product_id, customer_id, rating, body)
SELECT
    (SELECT product_id FROM products ORDER BY product_id OFFSET ((g - 1) % GREATEST((SELECT COUNT(*) FROM products), 1)) LIMIT 1),
    (SELECT user_id FROM users WHERE role = 'CUSTOMER' ORDER BY user_id OFFSET ((g - 1) % GREATEST((SELECT COUNT(*) FROM users WHERE role = 'CUSTOMER'), 1)) LIMIT 1),
    (g % 5) + 1,
    'Sample review #' || g
FROM generate_series(1, 400) AS g;

COMMIT;
