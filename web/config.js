// Calendar configuration. With SUPABASE_URL and SUPABASE_ANON_KEY empty, the
// calendar runs in local mode: one user, data in this browser's localStorage.
// Fill them in (see calendar-supabase/README.md) to get accounts, sharing and invites.
window.CAL_CONFIG = {
  SUPABASE_URL: "https://fkjasnmobqllruhrpuqb.supabase.co",
  SUPABASE_ANON_KEY: "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImZramFzbm1vYnFsbHJ1aHJwdXFiIiwicm9sZSI6ImFub24iLCJpYXQiOjE3OTY1MDAyNTQsImV4cCI6MjExMjA3NjI1NH0.PDLyZOEDFVeZgLifOYfz0TwID1l4g4Kz5tjI__Z4QQ8",
  // Public URL of the web version (Vercel). Shown as the link you can share.
  PUBLIC_URL: "https://calendar-seven-ochre.vercel.app",
  // Web AI endpoint (Supabase Edge Function "calendar-ai"). Defaults to
  // `${SUPABASE_URL}/functions/v1/calendar-ai` once Supabase is set.
  AI_ENDPOINT: "",
};
