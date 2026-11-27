
import { useState } from 'react'

const API_URL = 'http://127.0.0.1:8000'

function SafeDataMerge({
  datasetId,
  duplicateGroup,
  onBack,
  onResults
}) {
  const [mergeStatus, setMergeStatus] = useState('ready')
  const [mergedRecord, setMergedRecord] = useState(null)
  const [mergeResult, setMergeResult] = useState(null)
  const [error, setError] = useState('')

  const groupId = duplicateGroup?.duplicate_group_id
  const records = duplicateGroup?.records || []

  const fields = [
    ...new Set([
      ...records.flatMap(record => Object.keys(record)),
      ...Object.keys(mergedRecord || {})
    ])
  ].filter(
    field =>
      field.toLowerCase() !== 'id' &&
      !field.toLowerCase().endsWith('_id')
  )

  async function performMerge() {
    if (!datasetId || !groupId) {
      setError(
        'Dataset ID or duplicate group ID is missing. Please return and select a duplicate group.'
      )
      return
    }

    if (records.length < 2) {
      setError('At least two duplicate records are required.')
      return
    }

    try {
      setMergeStatus('processing')
      setError('')
      setMergedRecord(null)

      // Step 1: Perform backend safe merge validation
      const mergeResponse = await fetch(
        `${API_URL}/duplicate-groups/${groupId}/merge`,
        { method: 'POST' }
      )

      const mergeData = await mergeResponse.json()

      if (!mergeResponse.ok) {
        throw new Error(
          typeof mergeData.detail === 'string'
            ? mergeData.detail
            : JSON.stringify(mergeData.detail || mergeData)
        )
      }

      setMergedRecord(mergeData.merged_record)

      // Step 2: Generate the cleaned CSV and save merge results
      const cleanedResponse = await fetch(
        `${API_URL}/datasets/${datasetId}/generate-cleaned`,
        { method: 'POST' }
      )

      const cleanedData = await cleanedResponse.json()

      if (!cleanedResponse.ok) {
        throw new Error(
          typeof cleanedData.detail === 'string'
            ? cleanedData.detail
            : JSON.stringify(cleanedData.detail || cleanedData)
        )
      }

      setMergeResult(cleanedData)
      setMergeStatus('completed')

    } catch (err) {
      setError(err.message)
      setMergeStatus('failed')
    }
  }

  const validationChecks = [
    'Duplicate group identified',
    'Required fields validated',
    'Conflicting values reviewed',
    'Repair recommendations approved',
    'Data integrity check'
  ]

  const validationPassed = mergeStatus === 'completed'

  return (
    <div className="module-page">

      {/* Header */}
      <div className="module-header">
        <button className="back-button" onClick={onBack}>
          ← Merge Diagnostics
        </button>

        <div>
          <h1>Safe Data Merge</h1>
          <p>
            Review validation results before safely merging duplicate records.
          </p>
        </div>
      </div>

      {/* Merge Summary */}
      <div className="detection-summary">

        <div className="summary-card">
          <span>Dataset ID</span>
          <strong>{datasetId ?? '-'}</strong>
        </div>

        <div className="summary-card">
          <span>Duplicate Group</span>
          <strong>
            DG-{String(
              duplicateGroup?.group_number || ''
            ).padStart(3, '0')}
          </strong>
        </div>

        <div className="summary-card">
          <span>Records to Merge</span>
          <strong>{records.length}</strong>
        </div>

        <div className="summary-card">
          <span>Merge Status</span>
          <strong>
            {mergeStatus === 'completed'
              ? 'Completed'
              : mergeStatus === 'processing'
                ? 'Processing'
                : mergeStatus === 'failed'
                  ? 'Failed'
                  : 'Ready'}
          </strong>
        </div>

      </div>

      {/* Pre-Merge Validation */}
      <div className="dataset-card">

        <div className="dataset-title">
          <div>
            <h2>Pre-Merge Validation</h2>
            <p className="table-subtitle">
              Validation is enforced by the backend before merging.
            </p>
          </div>

          <span className="completed-badge">
            {validationPassed
              ? '✓ All Checks Passed'
              : mergeStatus === 'failed'
                ? 'Validation Failed'
                : 'Awaiting Backend Validation'}
          </span>
        </div>

        <div className="validation-list">

          {validationChecks.map((name, index) => (
            <div className="validation-item" key={index}>

              <div className="validation-check">
                {validationPassed ? '✓' : '○'}
              </div>

              <div>
                <strong>{name}</strong>
                <p>
                  {validationPassed
                    ? 'Backend merge operation completed successfully.'
                    : 'This check will be enforced by the backend during merging.'}
                </p>
              </div>

              <span className="validation-status">
                {validationPassed ? 'Passed' : 'Not Run'}
              </span>

            </div>
          ))}

        </div>
      </div>

      {/* Merge Preview */}
      <div className="dataset-card merge-preview-card">

        <div className="dataset-title">
          <div>
            <h2>Merge Preview</h2>
            <p className="table-subtitle">
              Actual duplicate records and the final merged values.
            </p>
          </div>
        </div>

        {records.length === 0 ? (
          <p>
            No duplicate records were received.
            Please return to Duplicate Detection.
          </p>
        ) : (

          <div style={{ overflowX: 'auto' }}>
            <table className="dataset-table">

              <thead>
                <tr>
                  <th>Field</th>

                  {records.map((record, index) => (
                    <th key={index}>Record {index + 1}</th>
                  ))}

                  <th>Final Value</th>
                </tr>
              </thead>

              <tbody>

                {fields.map(field => (
                  <tr key={field}>
                    <td>{field}</td>

                    {records.map((record, index) => (
                      <td key={index}>
                        {String(record[field] ?? '-')}
                      </td>
                    ))}

                    <td>
                      <strong>
                        {mergedRecord
                          ? String(mergedRecord[field] ?? '-')
                          : String(records[0]?.[field] ?? '-')}
                      </strong>
                    </td>
                  </tr>
                ))}

              </tbody>
            </table>
          </div>
        )}

      </div>

      {/* Error Message */}
      {error && (
        <div className="repair-message warning">
          ⚠ {error}
        </div>
      )}

      {/* Success Message */}
      {mergeStatus === 'completed' && (

        <div className="merge-success">

          <div className="merge-success-icon">✓</div>

          <div>
            <h3>Safe Merge Completed Successfully</h3>

            <p>
              Duplicate records were validated and merged.
              The cleaned dataset has been generated successfully.
            </p>

            <p>
              Original records: {mergeResult?.original_records}
              {' | '}
              Final records: {mergeResult?.cleaned_records}
              {' | '}
              Duplicates removed: {mergeResult?.duplicates_removed}
            </p>

          </div>

        </div>
      )}

      {/* Action Buttons */}
      <div className="merge-action-section">

        {mergeStatus !== 'completed' ? (

          <>

            <button
              className="perform-merge-button"
              onClick={performMerge}
              disabled={
                mergeStatus === 'processing' ||
                records.length < 2
              }
            >
              {mergeStatus === 'processing'
                ? 'Processing Merge...'
                : '✓ Perform Safe Merge'}
            </button>

            <p>
              The backend will verify approved repairs before
              generating the cleaned dataset.
            </p>

          </>

        ) : (

          <button
            className="view-results-button"
            onClick={onResults}
          >
            View Merge Results →
          </button>

        )}

      </div>

    </div>
  )
}

export default SafeDataMerge
