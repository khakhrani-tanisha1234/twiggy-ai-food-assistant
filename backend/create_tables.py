
from database import engine
from models import Base

# Create all tables defined in models.py
Base.metadata.create_all(bind=engine)

print("Database tables created successfully!")

for table_name in Base.metadata.tables:
    print("Created table:", table_name)
