
import { useEffect, useState } from 'react'

const API_URL = 'http://127.0.0.1:8000'

function MergeDiagnostics({
  datasetId,
  duplicateGroup,
  onBack,
  onMerge
}) {
  const [diagnostics, setDiagnostics] = useState([])
  const [selectedValues, setSelectedValues] = useState({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [approvingId, setApprovingId] = useState(null)

  const groupId = duplicateGroup?.duplicate_group_id

  // Convert conflicting values into an array if needed.
  function getValues(values) {
    if (Array.isArray(values)) return values

    if (typeof values === 'string') {
      try {
        const parsed = JSON.parse(values)
        return Array.isArray(parsed) ? parsed : [values]
      } catch {
        return values.split(',').map(value => value.trim())
      }
    }

    return []
  }

  // Load diagnostics and repair suggestions from the backend.
  useEffect(() => {
    async function loadDiagnostics() {
      if (!groupId) {
        setError('Duplicate group ID is missing. Please return to Duplicate Detection and select a group.')
        setLoading(false)
        return
      }

      try {
        setLoading(true)
        setError('')

        const diagnoseResponse = await fetch(
          `${API_URL}/duplicate-groups/${groupId}/diagnose`,
          { method: 'POST' }
        )

        if (!diagnoseResponse.ok) {
          throw new Error('Unable to diagnose duplicate records.')
        }

        const diagnoseData = await diagnoseResponse.json()

        let currentDiagnostics = diagnoseData.diagnostics || []

        // Request automated repair suggestions.
        // Request repair suggestions only for pending diagnostics.
          const hasPendingDiagnostics = currentDiagnostics.some(
            item => item.status !== 'approved'
          )

          if (hasPendingDiagnostics) {
            const repairResponse = await fetch(
              `${API_URL}/duplicate-groups/${groupId}/repair`,
              { method: 'POST' }
            )

          if (!repairResponse.ok) {
            throw new Error('Diagnostics completed, but repair suggestions could not be loaded.')
          }

          const repairData = await repairResponse.json()

          // Use updated diagnostic details if the repair API returns them.
          const repairedDiagnostics =
            Array.isArray(repairData)
              ? repairData
              : repairData.diagnostics || []

          if (repairedDiagnostics.length > 0) {
            currentDiagnostics = currentDiagnostics.map(item => {
              const repaired = repairedDiagnostics.find(
                result => result.id === item.id
              )
              return repaired ? { ...item, ...repaired } : item
            })
          }
        }

        setDiagnostics(currentDiagnostics)

        // Preselect suggested values when available.
        const initialValues = {}

        currentDiagnostics.forEach(item => {
          if (item.recommended_value !== null &&
              item.recommended_value !== undefined) {
            initialValues[item.id] = String(item.recommended_value)
          }
        })

        setSelectedValues(initialValues)
      } catch (err) {
        setError(err.message)
      } finally {
        setLoading(false)
      }
    }

    loadDiagnostics()
  }, [groupId])

  // Approve the selected value through the backend.
  async function approveRepair(diagnostic) {
    const approvedValue = selectedValues[diagnostic.id]

    if (!approvedValue) {
      alert('Please select a value before approving.')
      return
    }

    try {
      setApprovingId(diagnostic.id)

      const response = await fetch(
        `${API_URL}/diagnostics/${diagnostic.id}/approve?approved_value=${encodeURIComponent(approvedValue)}`,
        { method: 'PUT' }
      )

      const data = await response.json()

      console.log('Approval API response:', data)

      if (!response.ok) {
        const errorMessage =
          typeof data.detail === 'string'
            ? data.detail
            : JSON.stringify(data.detail || data)

        throw new Error(errorMessage || 'Unable to approve this repair.')
      }

      setDiagnostics(previous =>
        previous.map(item =>
          item.id === diagnostic.id
            ? {
                ...item,
                recommended_value: approvedValue,
                repair_action: 'manually_approved',
                status: 'approved'
              }
            : item
        )
      )
    } catch (err) {
      console.error('Approval error:', err)
      alert(err.message)
    }finally {
      setApprovingId(null)
    }
  }

  const allApproved = diagnostics.every(
    item => item.status === 'approved'
  )

  const records = duplicateGroup?.records || []
  const conflictFields = diagnostics.map(item => item.field_name)

  return (
    <div className="module-page">
      <div className="module-header">
        <button className="back-button" onClick={onBack}>
          ← Duplicate Detection
        </button>

        <div>
          <h1>Merge Diagnostics</h1>
          <p>
            Analyze duplicate records and identify potential data conflicts
            before merging.
          </p>
        </div>
      </div>

      {loading && <p>Analyzing duplicate records...</p>}

      {error && (
        <div className="repair-message warning">
          {error}
        </div>
      )}

      {!loading && !error && (
        <>
          {/* Dataset Information */}
          <div className="detection-summary">
            <div className="summary-card">
              <span>Dataset ID</span>
              <strong>{datasetId}</strong>
            </div>

            <div className="summary-card">
              <span>Duplicate Group</span>
              <strong>
                DG-{String(duplicateGroup?.group_number || '').padStart(3, '0')}
              </strong>
            </div>

            <div className="summary-card">
              <span>Records Compared</span>
              <strong>{records.length}</strong>
            </div>

            <div className="summary-card">
              <span>Similarity</span>
              <strong>
                {duplicateGroup?.similarity_score ?? 0}%
              </strong>
            </div>
          </div>

          {/* Diagnostic Status */}
          <div className="diagnostic-status">
            <div>
              <strong>Diagnostic analysis completed</strong>
              <p>
                The backend compared the duplicate records and identified
                conflicting fields.
              </p>
            </div>

            <span className="completed-badge">✓ Analyzed</span>
          </div>

          {/* Actual Record Comparison */}
          <div className="dataset-card">
            <div className="dataset-title">
              <div>
                <h2>Record Comparison</h2>
                <p className="table-subtitle">
                  Actual records retrieved from your uploaded dataset.
                </p>
              </div>
            </div>

            <div className="comparison-grid">
              {records.map((record, index) => (
                <div className="record-panel" key={index}>
                  <div className="record-header">
                    <span>Record {index + 1}</span>
                    <strong>
                      ID: {record.customer_id ?? record.id ?? index + 1}
                    </strong>
                  </div>

                  {Object.entries(record).map(([field, value]) => (
                    <div
                      className={`record-field ${
                        conflictFields.includes(field) ? 'conflict' : ''
                      }`}
                      key={field}
                    >
                      <span>{field}</span>
                      <strong>{String(value ?? '-')}</strong>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </div>

          {/* Actual Diagnostics */}
          <div className="dataset-card diagnostics-card">
            <div className="dataset-title">
              <div>
                <h2>Detected Issues</h2>
                <p className="table-subtitle">
                  Fields requiring attention before the merge.
                </p>
              </div>
            </div>

            <div className="diagnostic-list">
              {diagnostics.length === 0 ? (
                <div className="diagnostic-item match">
                  <span className="diagnostic-icon">✓</span>
                  <div>
                    <strong>No conflicting fields found</strong>
                    <p>The records have no conflicts requiring approval.</p>
                  </div>
                  <span className="diagnostic-label">Match</span>
                </div>
              ) : (
                diagnostics.map(item => {
                  const values = getValues(item.conflicting_values)

                  return (
                    <div
                      className={`diagnostic-item ${
                        item.status === 'approved' ? 'match' : 'warning'
                      }`}
                      key={item.id}
                    >
                      <span className="diagnostic-icon">
                        {item.status === 'approved' ? '✓' : '!'}
                      </span>

                      <div>
                        <strong>
                          {item.field_name} conflict detected
                        </strong>
                        <p>
                          Conflicting values: {values.join(' / ')}
                        </p>
                        <span className="diagnostic-label">
                          {item.status === 'approved'
                            ? 'Approved'
                            : 'Review required'}
                        </span>
                      </div>
                    </div>
                  )
                })
              )}
            </div>
          </div>

          {/* Repair Recommendation */}
          {diagnostics.length > 0 && (
            <div className="dataset-card repair-card">
              <div className="repair-heading">
                <div>
                  <h2>Recommended Repair</h2>
                  <p className="table-subtitle">
                    Review and approve a value for each conflicting field.
                  </p>
                </div>

                <span className="recommendation-badge">
                  Repair Suggestions
                </span>
              </div>

              {diagnostics.map(item => {
                const values = getValues(item.conflicting_values)

                return (
                  <div className="repair-comparison" key={item.id}>
                    <div>
                      <span>{item.field_name} — Current values</span>
                      <strong>{values.join(' / ')}</strong>
                    </div>

                    <span className="repair-arrow">→</span>

                    <div className="recommended-value">
                      <span>Select the value to keep</span>

                      <select
                        value={selectedValues[item.id] || ''}
                        disabled={item.status === 'approved'}
                        onChange={event =>
                          setSelectedValues(previous => ({
                            ...previous,
                            [item.id]: event.target.value
                          }))
                        }
                      >
                        <option value="">Select a value</option>

                        {values.map((value, index) => (
                          <option key={index} value={String(value)}>
                            {String(value)}
                          </option>
                        ))}
                      </select>
                    </div>

                    <button
                      className="primary-action"
                      disabled={
                        item.status === 'approved' ||
                        approvingId === item.id ||
                        !selectedValues[item.id]
                      }
                      onClick={() => approveRepair(item)}
                    >
                      {item.status === 'approved'
                        ? '✓ Approved'
                        : approvingId === item.id
                          ? 'Approving...'
                          : 'Approve Value'}
                    </button>
                  </div>
                )
              })}
            </div>
          )}

          {/* Continue */}
          <div className="continue-section">
            <button
              className="merge-next-button"
              onClick={onMerge}
              disabled={!allApproved}
            >
              Continue to Safe Data Merge →
            </button>

            {!allApproved && (
              <p>Approve all conflicting fields before continuing.</p>
            )}
          </div>
        </>
      )}
    </div>
  )
}

export default MergeDiagnostics
