// Batch upload parsing: csv, xlsx, txt, pdf-text.
//
// Returns a validation summary before anything is submitted -- a user who uploaded the wrong
// column should learn that from a preview, not from 10,000 failed predictions.

export async function parseUpload(buffer, mimetype) {
  throw new Error('Not implemented');
}
