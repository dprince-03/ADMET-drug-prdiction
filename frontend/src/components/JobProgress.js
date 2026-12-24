'use client';

/**
 * Polls `/v1/jobs/{id}`, shows "3,400 of 10,000", renders partial results as they arrive.
 *
 * Partial rendering matters: a batch that fails at row 9,000 still has 9,000 useful answers, and
 * making the user wait for a total that may never come wastes them.
 */

/**
 * @param {object} props
 * @param {string} props.jobId
 */
export default function JobProgress({ jobId }) {
  throw new Error('Not implemented');
}
