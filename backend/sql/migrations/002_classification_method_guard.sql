-- Close the SQL three-valued-logic gap in migration 001. CHECK accepts UNKNOWN,
-- so a classified row with a NULL method could previously pass the original
-- all-or-none constraint. Keep the original constraint and add this guard for
-- both new and already-migrated databases.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conname = 'service_requests_classification_method_guard'
                     AND conrelid = 'citylens.service_requests'::regclass) THEN
        ALTER TABLE citylens.service_requests
            ADD CONSTRAINT service_requests_classification_method_guard
            CHECK (main_category IS NULL OR classification_method IS NOT NULL);
    END IF;
END $$;
