import os

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://bitp:bitp@localhost:5432/bitp_test")
os.environ.setdefault("ROOT_ADMIN_SECRET", "test-root-secret-not-for-production")
os.environ.setdefault("SESSION_SECRET", "test-session-secret-not-for-production")
os.environ.setdefault("INVITATION_SIGNING_SECRET", "test-invitation-secret-not-for-production")
