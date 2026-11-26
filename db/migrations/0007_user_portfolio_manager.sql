-- 0007 · Which portfolios a user manages (Tracker Task 44, FR-27, owner's decision D12).
-- The data names each portfolio's manager (portfolios.portfolio_manager). A user who is
-- that manager carries the same name, and FRIIS shows them the rows of those portfolios
-- only. One name and nothing else about the person (ADR-005: store only what login and
-- access need). NULL: the user manages no portfolio, as every reviewer does.
-- With Auth0 (FRIIS_AUTH_MODE=auth0) there is no user row: the name is a claim in the
-- token. The column is added empty, so no stored row changes.

ALTER TABLE users
    ADD COLUMN portfolio_manager VARCHAR(120)
        CHECK (portfolio_manager <> '' AND portfolio_manager = btrim(portfolio_manager));
