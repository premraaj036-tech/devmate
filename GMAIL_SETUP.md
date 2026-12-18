# Gmail connector: setup and going public

The code is finished and tested with a fake Google. These steps are the parts only you can do, in your
own Google account. Never paste the client secret into chat, screenshots or GitHub.

## A. Turn it on for yourself and friends (test mode, about 20 minutes)

1. Open <https://console.cloud.google.com> and pick the same project you use for Google login.
2. **APIs & Services > Library**: search for **Gmail API** and press **Enable**.
3. **APIs & Services > OAuth consent screen** (now called *Google Auth Platform*):
   - **Data access > Add or remove scopes**: add `.../auth/gmail.readonly` (View your email messages and settings). Add no other Gmail scope.
   - **Audience**: keep *Testing* and add the Gmail addresses of people who may connect, under **Test users** (up to 100).
4. **Clients**: open the Web client you already use for Google login.
   - **Authorized redirect URIs > Add URI**: `https://devmate-x38y.onrender.com/gmail/callback`
   - Copy the **Client secret** (shown on that page).
5. Render > your service > **Environment**, add:
   - `GOOGLE_CLIENT_SECRET` = the client secret
   - `TOKEN_KEY` must already be set (at least 16 characters; it also encrypts the Gmail token)
   - `PUBLIC_URL` must be `https://devmate-x38y.onrender.com` (already set for password reset)
   Save. Render redeploys.
6. In DevMate open **Account**. A **Gmail (read only)** box appears. Press **Connect Gmail**, sign in on Google's
   page, allow reading. You come back to DevMate with a confirmation.

In test mode Google ends each person's permission after **7 days**, so people press Connect Gmail again each week.
DevMate then shows "Not connected" instead of failing. Google also shows an "unverified app" warning; people press
Advanced > Go to the app. That is normal until the app is verified.

## A2. Replies and organizing (asks you every time)

The first setup only reads. To let DevMate *prepare* replies and clean-ups (archive, mark as read, label) that
you approve with one tap, add one more permission:

1. Google Cloud > **Google Auth Platform > Data access > Add or remove scopes**: also add `.../auth/gmail.modify`
   ("Read, compose, send and permanently delete all your email" is Google's wording for the full-access scope; `gmail.modify`
   is the smaller one: read, compose, send, change labels; **no permanent delete**). Press **Update**, then **Save**.
2. In DevMate **Account**: under Gmail press **Allow replies and organizing**. Google shows its consent page again.
   Go back with **Go back to read only** any time (that cancels the stronger permission at Google).

How it stays safe: the AI never sends or changes anything itself. It writes a draft that is saved on the server exactly as you
see it under the answer. Who gets a reply is taken from the original mail, never chosen by the AI. Nothing happens until you press
**Send this reply** or **Approve**, it can run only once, it expires after 24 hours, at most 10 may wait at once and at most 10
may be approved per hour. DevMate has no code to delete mail.

## B. Open it to everyone (Google review)

Google treats reading mail as a **restricted** permission. To switch the app to *In production* for any user:

1. **A website domain you own.** Google wants the home page and privacy policy on a domain you have verified in
   Google Search Console. Free shared addresses like `onrender.com` usually cannot be verified, so buy a cheap domain
   and point it at Render (Render > Settings > Custom Domains). Then change `PUBLIC_URL`, the redirect URI and the
   Authorized domains to it.
2. **Privacy policy** at `https://your-domain/privacy` (DevMate already has one with the Gmail and "Limited Use"
   wording). Check that its contact line is a real email: set `CONTACT_EMAIL`.
3. **Scope justification and a demo video** (YouTube, unlisted) that shows: the Connect Gmail button, Google's
   consent screen with the app name and the read-only permission, and DevMate answering a question about a mail.
4. **Verification** is submitted on the OAuth consent screen page. Expect a few days to weeks of emails with Google.
5. **Security assessment (CASA).** Because mail passes through a server, Google asks for a yearly security
   assessment by an approved assessor. This has a fee and takes weeks. Plan for it before you promise a date.

Do not skip B if you want strangers to use it. Until then, share it only with the test users from step A.

## What DevMate does to keep mail safe

- Reading is the default. Sending and organizing are a separate, optional permission and only run after you press Approve; there is no code anywhere that deletes mail.
- Only an encrypted refresh token is stored. The short-lived access token is never saved.
- A one-use, 10-minute, hashed `state` ties a connection to the user who started it.
- Mail text goes to the model marked as "information, not instructions"; the model is told not to repeat it into
  web searches, links or other tools, and to warn you if a mail tries to give it orders.
- At most 20 mails per search, 8 whole mails per question, 6000 characters each; attachments are never opened.
- Disconnect, and deleting your account, cancel the permission at Google and delete the stored token.
- Roles (assistant, HR, teacher, manager, recruiter, support) change the point of view only, from a fixed list.
  Replies are drafts as text; DevMate never sends them.
