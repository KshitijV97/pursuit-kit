-- Run as project administrator when converting a private signup deployment.
-- Keep the original registration and all account data intact.
begin;
drop trigger if exists pursuit_private_signup on auth.users;
commit;
