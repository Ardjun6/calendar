#!/bin/bash

# Calendar Bot - Startup Script
# This script helps initialize and start the application

set -e

echo "=================================================="
echo "Calendar Bot - Startup Script"
echo "=================================================="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Function to print colored messages
print_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

print_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

print_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Check if .env file exists
if [ ! -f ".env" ]; then
    print_warn ".env file not found. Creating from .env.example..."
    if [ -f ".env.example" ]; then
        cp .env.example .env
        print_info ".env file created. Please edit it with your configuration."
    else
        print_error ".env.example not found. Please create .env manually."
        exit 1
    fi
fi

# Check if docker-compose is available
if ! command -v docker-compose &> /dev/null; then
    print_error "docker-compose not found. Please install Docker Compose."
    exit 1
fi

print_info "Starting services with Docker Compose..."
docker-compose up -d postgres

print_info "Waiting for PostgreSQL to be ready..."
sleep 5

# Check if database is initialized
print_info "Checking database status..."
DB_CHECK=$(docker-compose exec -T postgres psql -U calendar -d calendarbot -c "\dt" 2>&1 || echo "no tables")

if [[ "$DB_CHECK" == *"no tables"* ]] || [[ "$DB_CHECK" == *"Did not find any relations"* ]]; then
    print_warn "Database not initialized. Initializing now..."
    docker-compose exec -T app python scripts/init_db.py || {
        print_error "Failed to initialize database. Trying with alembic..."
        docker-compose exec -T app alembic upgrade head
    }
    print_info "Database initialized successfully!"
else
    print_info "Database already initialized."
fi

print_info "Starting application..."
docker-compose up -d app

print_info "Waiting for application to start..."
sleep 3

# Health check
print_info "Performing health check..."
HEALTH_CHECK=$(curl -s http://localhost:8080/api/health 2>&1 || echo "failed")

if [[ "$HEALTH_CHECK" == *"status"* ]]; then
    print_info "✓ Application is running successfully!"
    echo ""
    echo "=================================================="
    echo "Application URLs:"
    echo "=================================================="
    echo "Web Interface:    http://localhost:8080"
    echo "API Documentation: http://localhost:8080/api/docs"
    echo "Health Check:     http://localhost:8080/api/health"
    echo ""
    echo "To view logs:     docker-compose logs -f app"
    echo "To stop:          docker-compose down"
    echo "=================================================="
else
    print_error "Health check failed. Please check logs with: docker-compose logs app"
    exit 1
fi
