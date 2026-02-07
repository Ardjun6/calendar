# 🚀 Quick Start Guide - Fixed Calendar Application

## What Was Fixed

Your login and registration weren't working due to:
1. **Poor error handling** - JavaScript couldn't properly parse server errors
2. **Missing debug info** - No way to see what was actually failing
3. **Silent failures** - Errors weren't being displayed to users

All of these have been fixed! ✅

## Getting Started (3 Easy Steps)

### Step 1: Extract and Navigate
```bash
unzip calendar-fix.zip
cd calendar-fix
```

### Step 2: Start Everything
```bash
# Make start script executable
chmod +x start.sh

# Run it!
./start.sh
```

The script will:
- ✓ Check your environment
- ✓ Start PostgreSQL
- ✓ Initialize the database
- ✓ Start the application
- ✓ Run health checks

### Step 3: Open Your Browser
Go to: **http://localhost:8080**

## Testing the Fix

### Option 1: Use the Main UI
1. Open http://localhost:8080
2. Click "Registreren" to create an account
3. Fill in the form (remember the password requirements!)
4. After registering, log in

### Option 2: Use the Test Page
1. Open `test-auth.html` in your browser
2. Click through each test button to verify endpoints work
3. Watch the results appear with actual API responses

### Option 3: Use curl
```bash
# Register
curl -X POST http://localhost:8080/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"test@example.com","username":"testuser","password":"Test123!@#"}'

# Login
curl -X POST http://localhost:8080/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email_or_username":"testuser","password":"Test123!@#"}'
```

## Password Requirements Reminder

Your password must have:
- ✓ At least 8 characters
- ✓ One uppercase letter (A-Z)
- ✓ One lowercase letter (a-z)
- ✓ One number (0-9)
- ✓ One special character (!@#$%^&*()_+-=[]{}|;:,.<>?)

**Example:** `MyPassword123!`

## Debugging Tips

### Check if everything is running:
```bash
docker-compose ps
```

### View application logs:
```bash
docker-compose logs -f app
```

### Check browser console:
Press **F12** in your browser to see detailed debug info, including:
```
Attempting login for: yourUsername
Login response: {token: "...", user: {...}}
```

## Common Issues

### "Cannot connect to server"
```bash
# Check if services are running
docker-compose ps

# Restart if needed
docker-compose restart
```

### Database errors
```bash
# Reinitialize database
docker-compose exec app python scripts/init_db.py
```

### Port already in use
```bash
# Change the port in docker-compose.yml
# Look for "8080:8080" and change the first number
ports:
  - "8081:8080"  # Now use http://localhost:8081
```

## What's Different Now?

### Better Error Messages
**Before:** *Silent failure, no feedback*  
**After:** "Wachtwoord moet minimaal één hoofdletter bevatten"

### Console Logging
**Before:** *No debug information*  
**After:** See every request and response in browser console

### Network Error Handling
**Before:** *Generic JavaScript error*  
**After:** "Kan geen verbinding maken met de server. Controleer of de API actief is."

## Files You Should Know About

- `start.sh` - One-command startup script
- `test-auth.html` - Simple authentication tester
- `TROUBLESHOOTING.md` - Detailed troubleshooting guide
- `FIX_SUMMARY.md` - Technical details of what was fixed
- `docker-compose.yml` - Service configuration
- `.env.example` - Environment variables template

## Need More Help?

1. Check `TROUBLESHOOTING.md` for detailed solutions
2. Look at `FIX_SUMMARY.md` for technical details
3. Check browser console (F12) for error messages
4. View application logs: `docker-compose logs -f app`

## Success Checklist

After running `./start.sh`, verify:

- [ ] http://localhost:8080/api/health returns `{"status": "ok"}`
- [ ] http://localhost:8080/api/docs shows API documentation
- [ ] http://localhost:8080 shows the login screen
- [ ] Browser console (F12) shows no red errors
- [ ] You can register a new account
- [ ] You can log in with your credentials
- [ ] After login, you see either the dashboard or Trello board

If all boxes are checked, you're good to go! 🎉

## Discord Integration (Optional)

To use calendar features:
1. Log in to your account
2. Go to Settings
3. Add your Discord User ID
4. Save changes
5. Now you can access calendar views!

Without a Discord ID, you can still use the Trello board feature.

---

**Need help?** Check the TROUBLESHOOTING.md file or the browser console for detailed error messages.
