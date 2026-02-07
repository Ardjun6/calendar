# Troubleshooting Login/Registration Issues

## Common Issues and Solutions

### 1. Cannot Connect to Server

**Symptom:** Error message "Kan geen verbinding maken met de server"

**Solution:**
- Make sure the API server is running
- Check if you can access `http://localhost:8080/api/docs` in your browser
- Verify that Docker containers are running: `docker-compose ps`

### 2. Database Not Initialized

**Symptom:** 500 Internal Server Error or "Table does not exist" errors

**Solution:**
```bash
# Initialize the database
docker-compose up -d postgres
docker-compose exec app python scripts/init_db.py

# Or run migrations
docker-compose exec app alembic upgrade head
```

### 3. CORS Errors

**Symptom:** Browser console shows "CORS policy" errors

**Solution:**
- Check the `ALLOWED_ORIGINS` environment variable in `.env` or `docker-compose.yml`
- Make sure it includes your frontend URL (e.g., `http://localhost:8080`)

### 4. Password Requirements Not Met

**Password must contain:**
- At least 8 characters
- At least one uppercase letter
- At least one lowercase letter
- At least one digit
- At least one special character (!@#$%^&*()_+-=[]{}|;:,.<>?)

### 5. Rate Limiting

**Symptom:** "Te veel pogingen" (Too many attempts)

**Solution:**
- Wait 5 minutes before trying again
- Rate limit is 10 attempts per minute per IP address

## Running the Application

### Using Docker Compose (Recommended)

```bash
# Start all services
docker-compose up -d

# View logs
docker-compose logs -f app

# Stop services
docker-compose down
```

### Manual Setup

```bash
# Install dependencies
pip install -r requirements.txt

# Set environment variables
export DATABASE_URL="postgresql+asyncpg://calendar:calendar@localhost:5432/calendarbot"
export DISCORD_TOKEN="your_discord_token_here"
export API_ENABLED="true"
export API_HOST="0.0.0.0"
export API_PORT="8080"

# Initialize database
python scripts/init_db.py

# Run the application
python src/main.py
```

## Checking Application Status

1. **Health Check:**
   ```bash
   curl http://localhost:8080/api/health
   ```

2. **API Documentation:**
   Open http://localhost:8080/api/docs in your browser

3. **Check Database Connection:**
   ```bash
   docker-compose exec postgres psql -U calendar -d calendarbot -c "\dt"
   ```

## Debug Mode

To enable detailed logging:

```bash
# Add to .env file or export
export LOG_LEVEL="DEBUG"
export LOG_FORMAT="text"

# Restart the application
docker-compose restart app
```

Then check browser console (F12) for detailed error messages.

## Still Having Issues?

1. Check the browser console (F12) for JavaScript errors
2. Check application logs: `docker-compose logs -f app`
3. Check database logs: `docker-compose logs -f postgres`
4. Verify environment variables are set correctly
5. Make sure all required services are running: `docker-compose ps`

## Fixed Issues in This Version

- ✅ Improved error handling in authentication requests
- ✅ Better handling of non-JSON error responses
- ✅ Added detailed console logging for debugging
- ✅ Improved CORS configuration
- ✅ Better network error messages
