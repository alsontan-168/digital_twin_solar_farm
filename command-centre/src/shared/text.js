// Small wording helpers shared by the farm and the dashboard.

/** An approval's decision as a word: the platform sends either 'approved' or its decision record {by, decision, comment}. */
export function decisionOf(data) {
  const d = data && data.decision;
  const word = typeof d === 'string' ? d : d && typeof d.decision === 'string' ? d.decision : '';
  return { approve: 'approved', reject: 'rejected' }[word] || word;
}
