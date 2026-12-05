# Supabase-backend voor de agenda

1. Maak een nieuw Supabase-project aan en noteer de projectreferentie, project-URL en openbare anon-sleutel.
2. Open **SQL Editor**, plak de inhoud van `schema.sql` en voer het script uit. Nieuwe gebruikers krijgen automatisch het profiel en de agenda **Mijn agenda**. Voer het schema uit voordat gebruikers zich registreren.
3. Schakel **Email** in bij de aanmeldingsmethoden onder **Authentication**. Stel na de Vercel-deploy bij **URL Configuration** de **Site URL** in op de publieke agenda-URL, zodat e-mailbevestigingen naar de agenda terugleiden.
4. Installeer de Supabase CLI en voer vanaf de hoofdmap van deze repository de volgende opdrachten uit. De tijdelijke werkmap geeft de CLI de verwachte structuur `supabase/functions`.

   ```sh
   supabase login
   project_ref='jouw-projectreferentie'
   cli_dir="$(mktemp -d)"
   supabase init --workdir "$cli_dir"
   mkdir -p "$cli_dir/supabase/functions"
   cp -R supabase/functions/calendar-ai "$cli_dir/supabase/functions/"
   supabase secrets set --workdir "$cli_dir" --project-ref "$project_ref" ANTHROPIC_API_KEY='jouw-anthropic-sleutel'
   supabase functions deploy calendar-ai --workdir "$cli_dir" --project-ref "$project_ref" --no-verify-jwt
   ```

   De functie controleert het sessietoken zelf met Supabase Auth. Stel eventueel ook het geheim `CALENDAR_AI_MODEL` in voor een ander model dan `claude-sonnet-5-5`. [Supabase CLI en Edge Functions](https://supabase.com/docs/guides/functions/quickstart) · [Geheimen instellen](https://supabase.com/docs/guides/functions/secrets)

5. Vul in `web/config.js` de project-URL in bij `SUPABASE_URL`, de openbare anon-sleutel bij `SUPABASE_ANON_KEY` en de publieke Vercel-URL bij `PUBLIC_URL`. Bewaar de Anthropic-sleutel uitsluitend bij de Edge Function.
6. Importeer de repository in Vercel, stel **Root Directory** in op `web` en kies **Other** als **Framework Preset**. Laat de buildopdracht leeg en gebruik `.` als uitvoermap als Vercel om een uitvoermap vraagt. De map bevat al een statische `index.html`. Een `vercel.json` is bij deze instellingen overbodig. Werk `PUBLIC_URL` en de Supabase **Site URL** bij zodra de definitieve URL bekend is. [Vercel-instellingen voor statische sites](https://vercel.com/kb/guide/why-is-my-deployed-project-giving-404)
