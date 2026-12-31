# Notes API

A practice project for RepoGenius AI. Some of the claims below are wrong on purpose.

- Notes are saved in a SQLite database.
- Passwords are hashed with bcrypt before they are stored.
- Login is limited to 5 attempts per minute for each user.
- Every list endpoint returns results in pages of 20.
- Users can export their notes as a PDF.
- The API answers most requests in under 50 milliseconds.
- Built with FastAPI.
