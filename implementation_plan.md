# MongoDB & Pinecone Implementation Plan

I will implement the backend architecture we discussed to store student (user) profiles in MongoDB and their embeddings in Pinecone.

## User Review Required

> [!WARNING]
> This implementation will introduce two new external dependencies (`pymongo` and `pinecone-client`) and requires you to set up accounts for MongoDB Atlas and Pinecone. The app will be designed to start up successfully even if you haven't set these up yet, but the "Save Profile" feature will return an error until you provide the API keys.

## Proposed Changes

### `backend/requirements.txt`
- [MODIFY] Add `pymongo>=4.6.0` and `pinecone-client>=3.2.2`. (Note: `sentence-transformers` is already installed in your project).

### `backend/app.py`
- [MODIFY] Import `pymongo`, `pinecone`, and `SentenceTransformer`.
- [MODIFY] Add a lazy-loading initialization block for MongoDB and Pinecone connections so the app doesn't crash on boot if the `.env` variables (`MONGO_URI`, `PINECONE_API_KEY`, `PINECONE_INDEX_NAME`) are missing.
- [NEW] Add a `POST /api/user/profile` endpoint that:
  1. Accepts JSON containing a `user_id`, `role` ("student"), and `extracted_profile`.
  2. Saves the structured JSON profile into MongoDB's `users` collection.
  3. Formats the skills and experience into a text block, converts it to a vector using the existing `SentenceTransformer` model, and upserts it into the Pinecone index.

### `frontend/js/dashboard.js`
- [MODIFY] Update the `saveUserProfile()` function (that we stubbed out earlier) to actually send a `POST` fetch request to `/api/user/profile` with the extracted resume data and a mock `user_id` (since full auth isn't built yet).

## Verification Plan & Running the App

After implementing this, I will also provide you with a detailed `README` or instructions on exactly how to:
1. Get the MongoDB and Pinecone keys.
2. Add them to your `.env` file.
3. Start the Flask backend.
4. Run the frontend.
