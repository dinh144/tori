INSERT INTO pickup_slots (store_id, starts_at, ends_at, capacity)
SELECT id, date_trunc('day', clock_timestamp()) + interval '2 days 3 hours',
    date_trunc('day', clock_timestamp()) + interval '2 days 4 hours', 60
FROM stores WHERE code = 'hcmc';

UPDATE inventory SET on_hand = 60
WHERE variant_id IN (SELECT id FROM variants WHERE sku IN
        ('TORI-WAHOO-RPM-CADENCE-SENSOR-1', 'TORI-GIANT-PATH-MIPS-1', 'TORI-GIANT-PATH-MIPS-2',
        'TORI-BROMPTON-C-LINE-4-SPEED-1', 'TORI-BROMPTON-ELECTRIC-C-LINE-4-SPEED-8',
        'TORI-BONTRAGER-HANDLEBAR-WATER-BOTTLE-CAGE-CLAMP-1'))
    AND store_id = (SELECT id FROM stores WHERE code = 'hcmc');

UPDATE inventory SET on_hand = 0
WHERE variant_id = (SELECT id FROM variants WHERE sku = 'TORI-SAHOO-12-IN-1-MULTI-TOOL-1')
    AND store_id = (SELECT id FROM stores WHERE code = 'hanoi');

INSERT INTO delivery_localities (code) VALUES ('e2e-aftercare');
INSERT INTO delivery_coverage (locality, store_id, lead_days)
SELECT 'e2e-aftercare', id, 1 FROM stores WHERE code = 'hcmc';
INSERT INTO shipping_weight_bands (locality, max_weight_grams, fee_vnd)
VALUES ('e2e-aftercare', 10000, 50000);

-- A parcel inside the city, for the map of the simulated delivery.
INSERT INTO delivery_localities (code) VALUES ('ho-chi-minh') ON CONFLICT DO NOTHING;
INSERT INTO delivery_coverage (locality, store_id, lead_days)
SELECT 'ho-chi-minh', id, 1 FROM stores WHERE code = 'hcmc' ON CONFLICT DO NOTHING;
INSERT INTO shipping_weight_bands (locality, max_weight_grams, fee_vnd)
VALUES ('ho-chi-minh', 10000, 30000) ON CONFLICT DO NOTHING;

INSERT INTO users (id, email, password_hash, role, store_id)
SELECT gen_random_uuid(), 'aftercare-staff@example.test',
    '$argon2id$v=19$m=65536,t=3,p=4$CvAhOa/QRDyaenesIEiV7Q$9Pqwf7rA2X8nv0DEl1wNjvpAry44v6VfgWBhpAfA0YQ', 'staff', id
FROM stores WHERE code = 'hcmc';

INSERT INTO users (id, email, password_hash, role)
SELECT gen_random_uuid(), 'delivery-admin@example.test', password_hash, 'admin'
FROM users WHERE email = 'aftercare-staff@example.test';

-- Buyers per browser size who pay at the counter and at the door (a cart each), and a colleague of the other store.
INSERT INTO users (id, email, password_hash, role, email_verified_at)
SELECT gen_random_uuid(), 'cash-' || size || '@example.test', password_hash, 'customer', now()
FROM users CROSS JOIN (VALUES ('desktop'), ('phone'), ('door-desktop'), ('door-phone'), ('keyboard-desktop'), ('keyboard-phone')) AS sizes(size)
WHERE email = 'aftercare-staff@example.test';
INSERT INTO users (id, email, password_hash, role, store_id)
SELECT gen_random_uuid(), 'cash-other-store@example.test', password_hash, 'staff', stores.id
FROM users CROSS JOIN stores WHERE email = 'aftercare-staff@example.test' AND stores.code <> 'hcmc' LIMIT 1;

-- One buyer per browser size for the accessory review test.
INSERT INTO users (id, email, password_hash, role)
SELECT gen_random_uuid(), 'reviewer-' || size || '@example.test', password_hash, 'customer'
FROM users CROSS JOIN (VALUES ('desktop'), ('phone')) AS sizes(size)
WHERE email = 'aftercare-staff@example.test';

-- One buyer per browser size who may vote.
INSERT INTO users (id, email, password_hash, role, email_verified_at)
SELECT gen_random_uuid(), 'voter-' || size || '@example.test', password_hash, 'customer', clock_timestamp()
FROM users CROSS JOIN (VALUES ('desktop'), ('phone')) AS sizes(size)
WHERE email = 'aftercare-staff@example.test';

INSERT INTO workshop_days (store_id, day, intervals)
SELECT id, (clock_timestamp() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date + offset_days, '[[480,1020]]'
FROM stores CROSS JOIN generate_series(2, 5) AS days(offset_days) WHERE code = 'hcmc'
ON CONFLICT (store_id, day) DO NOTHING;

UPDATE discount_policy SET cap_bps = 10000 WHERE id = 1;
INSERT INTO discount_codes (code, kind, value, stackable, active, starts_at)
VALUES ('E2E-FREE', 'percent', 10000, true, true, '2000-01-01T00:00:00Z')
ON CONFLICT (code) DO NOTHING;

-- One customer per browser size, each with 20,000 points from an earlier closed order.
WITH customer AS (
    INSERT INTO users (id, email, password_hash, role, email_verified_at)
    SELECT gen_random_uuid(), 'rewards-' || size || '@example.test', password_hash, 'customer', now()
    FROM users CROSS JOIN (VALUES ('desktop'), ('phone')) AS sizes(size)
    WHERE email = 'aftercare-staff@example.test'
    RETURNING id
), past_checkout AS (
    INSERT INTO checkouts (id, user_id, is_current)
    SELECT gen_random_uuid(), id, false FROM customer RETURNING id, user_id
), past_quote AS (
    INSERT INTO quotes (id, checkout_id, cart_revision, expires_at, snapshot)
    SELECT gen_random_uuid(), id, 1, now(), '{}' FROM past_checkout RETURNING id, checkout_id
), past_order AS (
    INSERT INTO orders (id, checkout_id, quote_id, principal, request_key, request_digest, state, deadline, currency, total_minor, snapshot)
    SELECT gen_random_uuid(), past_checkout.id, past_quote.id, user_id, 'rewards-fixture', 'fixture', 'closed', now(), 'VND', 0, '{}'
    FROM past_checkout JOIN past_quote ON past_quote.checkout_id = past_checkout.id
    RETURNING id, principal
), account AS (
    INSERT INTO reward_accounts (user_id) SELECT id FROM customer RETURNING user_id
)
INSERT INTO reward_entries (key, user_id, order_id, kind, points, usable_at, expires_at)
SELECT 'earn:' || past_order.id || lot.name, user_id, past_order.id, 'earn', lot.points, now() + lot.usable, now() + lot.expires
FROM past_order JOIN account ON account.user_id = past_order.principal
CROSS JOIN (VALUES
    ('', 20000, interval '-1 day', interval '200 days'),
    (':waiting', 12990, interval '5 days', interval '370 days')
) AS lot(name, points, usable, expires);

-- One customer per browser size whose bike was last in the workshop 300 days ago.
WITH customer AS (
    INSERT INTO users (id, email, password_hash, role, email_verified_at)
    SELECT gen_random_uuid(), 'offers-' || size || '@example.test', password_hash, 'customer', now()
    FROM users CROSS JOIN (VALUES ('desktop'), ('phone')) AS sizes(size)
    WHERE email = 'aftercare-staff@example.test'
    RETURNING id
), visit AS (
    INSERT INTO bookings (id, service_code, service_revision, name, store_id, day, starts_at, ends_at, completed_at, state, gross_minor, discount_minor, net_minor, policy)
    SELECT customer.id, 'ride-ready', 1, 'Fixture', day.store_id, day.day, now() - interval '300 days', now() - interval '300 days' + interval '1 hour', now() - interval '300 days', 'completed', 0, 0, 0, '{}'
    FROM customer CROSS JOIN (SELECT store_id, day FROM workshop_days ORDER BY store_id, day LIMIT 1) AS day
    RETURNING id
)
INSERT INTO assessments (booking_id, principal, request_key, request_data, response_data)
SELECT id, id, 'offers-fixture', '{}', '{}' FROM visit;

-- Two slow goods per browser size for the price suggestions: all their stock came 200 days ago, from the demo history.
INSERT INTO users (id, email, password_hash, role)
SELECT gen_random_uuid(), 'e2e-kho@demo-activity.test', password_hash, 'customer'
FROM users WHERE email = 'aftercare-staff@example.test';
INSERT INTO desk_stock_movements (store_id, variant_id, lot, revision, actor_id, action, delta, reason, recorded_at)
SELECT inventory.store_id, variants.id, inventory.lot, inventory.revision, users.id, 'receive', inventory.on_hand, 'Dữ liệu demo: nhập hàng mẫu', now() - interval '200 days'
FROM inventory JOIN variants ON variants.id = inventory.variant_id JOIN users ON users.email = 'e2e-kho@demo-activity.test'
WHERE variants.sku IN (
    'TORI-RAPHA-WOMENS-CORE-BIB-SHORTS-1', 'TORI-GIANT-ULTRA-LIGHT-PEDALS-1',
    'TORI-CASTELLI-ENTRATA-2-BIBSHORT-1', 'TORI-GIANT-TRANSFER-LONG-SLEEVE-JERSEY-1'
);

-- Finished repairs, three per browser size: two that are not paid yet, one of an account and one of a guest whose session
-- token is 'repair-guest-<size>', and one ('old') from before repair payments, of a guest with 'repair-old-<size>'. The shop only takes a work report after the planned time, so a test cannot make them.
WITH visitor AS (
    SELECT md5('repair-' || owner || '-' || size)::uuid AS id, owner, size
    FROM (VALUES ('desktop'), ('phone')) AS sizes(size) CROSS JOIN (VALUES ('account'), ('guest'), ('old')) AS owners(owner)
), account AS (
    INSERT INTO users (id, email, password_hash, role, email_verified_at)
    SELECT visitor.id, 'repair-' || size || '@example.test', password_hash, 'customer', now()
    FROM visitor CROSS JOIN users WHERE owner = 'account' AND email = 'aftercare-staff@example.test'
), guest AS (
    INSERT INTO guest_sessions (id, token_hash, expires_at)
    SELECT id, sha256(convert_to('repair-' || owner || '-' || size, 'UTF8')), now() + interval '30 days' FROM visitor WHERE owner <> 'account'
), place AS (
    SELECT store_id, day FROM workshop_days JOIN stores ON stores.id = store_id WHERE code = 'hcmc' ORDER BY day LIMIT 1
), visit AS (
    INSERT INTO bookings (id, service_code, service_revision, name, store_id, day, starts_at, ends_at, completed_at, state, gross_minor, discount_minor, net_minor, policy)
    SELECT visitor.id, 'repair-assessment', 1, 'Fixture', store_id, day, now() - interval '3 hours', now() - interval '150 minutes', now() - interval '150 minutes', 'completed', 0, 0, 0, '{}'
    FROM visitor CROSS JOIN place
), work AS (
    INSERT INTO bookings (id, service_code, service_revision, name, store_id, day, starts_at, ends_at, completed_at, state, reason, gross_minor, discount_minor, net_minor, policy)
    SELECT md5('work-' || visitor.id)::uuid, 'repair-assessment', 1, 'Repair', store_id, day, now() - interval '2 hours', now() - interval '1 hour', now() - interval '1 hour', 'completed', 'finished', 0, 0, 0, '{}'
    FROM visitor CROSS JOIN place
), assessment AS (
    INSERT INTO assessments (booking_id, principal, request_key, request_data, response_data)
    SELECT id, id, 'repair-fixture', jsonb_build_object('contact', CASE owner WHEN 'guest' THEN 'khach-sua-xe-' WHEN 'old' THEN 'khach-cu-' ELSE 'repair-' END || size || '@example.test'), '{}' FROM visitor
), quote AS (
    INSERT INTO repair_quotes (assessment_id, version, author_id, issued_at, reason, starts_at, decision, decided_at, decided_by, work_booking_id, payment_untracked)
    SELECT visitor.id, 1, users.id, now() - interval '140 minutes', 'Má phanh sau đã mòn', now() - interval '2 hours', 'accepted', now() - interval '130 minutes', visitor.id, md5('work-' || visitor.id)::uuid, owner = 'old'
    FROM visitor CROSS JOIN users WHERE email = 'aftercare-staff@example.test'
)
INSERT INTO repair_lines (assessment_id, version, ordinal, scope)
SELECT visitor.id, 1, ordinal, scope
FROM visitor CROSS JOIN (
    SELECT 0 AS ordinal, '{"kind": "labour", "description": "Thay má phanh và căn chỉnh phanh sau", "amount_vnd": 150000, "minutes": 60}'::jsonb AS scope
    UNION ALL
    SELECT 1, jsonb_build_object('kind', 'part', 'description', 'Má phanh đĩa Shimano B05S-RX', 'amount_vnd', 185000, 'minutes', 0, 'part', jsonb_build_object('variant_id', id, 'lot', 'E2E', 'quantity', 1), 'fit_evidence_id', 1)
    FROM variants WHERE sku = 'TORI-WAHOO-RPM-CADENCE-SENSOR-1'
) AS line;
