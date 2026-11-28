const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

// Backend case IDs are UUIDs. People read and compare the first eight characters; links keep the full ID.
// Other IDs (such as sample ones) are shown as they are.
export const shortCaseId = (id: string) => (UUID.test(id) ? id.slice(0, 8).toUpperCase() : id)

// The name people use for a case: the reference code the reporter was given, the same one shown in the mobile app.
export const caseLabel = (item: { id: string; referenceCode?: string }) => item.referenceCode ?? shortCaseId(item.id)
export const actionCaseLabel = (item: { caseId: string; referenceCode?: string }) =>
  item.referenceCode ?? shortCaseId(item.caseId)
