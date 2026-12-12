---
first_name: Prénom
last_name: Nom
email: prenom.nom@example.com
phone: "+33 6 00 00 00 00"
address: "1 rue Exemple, 31000 Toulouse"
linkedin: https://www.linkedin.com/in/your-profile
github: https://github.com/your-handle
website: ""
---

# Identity

Copy this note to `2-profiles/identity.md` (shared by every Profile) and replace every value with your own.
It is gitignored, and only code reads it: agents are denied from reading it.

- Keys the pipeline knows: `first_name`, `last_name`, `email`, `phone`,
  `address`, `linkedin`, `github`, `website`. They become the placeholders
  `{{FIRST_NAME}}`, `{{LAST_NAME}}`, `{{EMAIL}}`, `{{PHONE}}`, `{{ADDRESS}}`,
  `{{LINKEDIN_URL}}`, `{{GITHUB_URL}}` and `{{WEBSITE_URL}}`.
- An empty value is ignored (no placeholder for it). Any other key you add
  becomes a placeholder named after it in capitals.
- Values are used to strip your details from alert emails and the CV, and to
  fill the Send pack. Never type them into a Posting, Application or Draft.
