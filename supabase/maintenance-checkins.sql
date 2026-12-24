CREATE TABLE public.maintenance_visits (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 rental_id text NOT NULL REFERENCES public.rentals(id),
 courier_id text NOT NULL REFERENCES public.couriers(id),
 vehicle_id text NOT NULL REFERENCES public.vechicles(id),
 arrived_at timestamptz NOT NULL DEFAULT now(),
 status text NOT NULL DEFAULT 'arrived' CHECK (status IN ('arrived','completed','not_completed')),
 confirmed_at timestamptz,
 confirmed_by_telegram_id text,
 notes text,
 CONSTRAINT maintenance_confirmation_check CHECK (
  (status = 'arrived' AND confirmed_at IS NULL AND confirmed_by_telegram_id IS NULL)
  OR (status IN ('completed','not_completed') AND confirmed_at IS NOT NULL AND confirmed_by_telegram_id IS NOT NULL)
 )
);
ALTER TABLE public.maintenance_visits ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.maintenance_visits FROM anon, authenticated, PUBLIC;
GRANT SELECT, INSERT, UPDATE ON TABLE public.maintenance_visits TO service_role;
CREATE UNIQUE INDEX maintenance_one_open_visit_per_rental ON public.maintenance_visits (rental_id) WHERE status = 'arrived';
CREATE INDEX maintenance_courier_time_idx ON public.maintenance_visits (courier_id, arrived_at DESC);
CREATE INDEX maintenance_vehicle_time_idx ON public.maintenance_visits (vehicle_id, arrived_at DESC);
COMMENT ON TABLE public.maintenance_visits IS 'KrasBike maintenance check-ins; backend must derive courier and vehicle from verified active rental. Test data only in this project pending production data hosting.';