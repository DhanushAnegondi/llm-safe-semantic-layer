create temp table in_orders (
  order_id uuid, customer_id uuid, restaurant_id bigint, courier_id uuid, delivery_zone_id smallint, status text,
  placed_at timestamptz, accepted_at timestamptz, courier_assigned_at timestamptz, picked_up_at timestamptz,
  delivered_at timestamptz, cancelled_at timestamptz, rejected_at timestamptz, cancel_reason text, distance_m int,
  subtotal_cents int, delivery_fee_cents int, service_fee_cents int, small_order_fee_cents int, discount_cents int,
  tip_cents int, total_cents int, promo_code text, item_count int, last_seq int, last_arrival_hour timestamptz
) on commit drop;
create temp table in_items (
  order_id uuid, line_no smallint, menu_item_id uuid, restaurant_id bigint, delivery_zone_id smallint,
  quantity smallint, unit_price_cents int, placed_at timestamptz
) on commit drop;
create temp table in_refunds (
  refund_id uuid, order_id uuid, delivery_zone_id smallint, menu_item_id uuid, reason text, amount_cents int,
  refunded_at timestamptz, order_placed_at timestamptz
) on commit drop;
