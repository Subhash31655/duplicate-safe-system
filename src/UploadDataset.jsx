
import { useState, useEffect } from 'react'
import { apiClient } from './api/client'

function UploadDataset({ onBack, onViewDataset }) {
  const [file, setFile] = useState(null)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')
  const [uploadedDatasetId, setUploadedDatasetId] = useState(null)
  const [loading, setLoading] = useState(false)
  const [uploadConfig, setUploadConfig] = useState({
    max_file_size_mb: 10,
    max_file_size_bytes: 10 * 1024 * 1024,
    max_rows: 1000
  })

  useEffect(() => {
    let cancelled = false

    apiClient
      .getUploadConfig()
      .then((cfg) => {
        if (!cancelled && cfg) {
          setUploadConfig(cfg)
        }
      })
      .catch(() => {
        // Keep safe defaults if config fetch fails
      })

    return () => {
      cancelled = true
    }
  }, [])

  function handleFileChange(event) {
    const selectedFile = event.target.files[0]

    setError('')
    setSuccess('')
    setUploadedDatasetId(null)
    setFile(null)

    if (!selectedFile) return

    if (!selectedFile.name.toLowerCase().endsWith('.csv')) {
      setError('Please select a CSV file.')
      event.target.value = ''
      return
    }

    if (selectedFile.size > uploadConfig.max_file_size_bytes) {
      setError(`File size must be ${uploadConfig.max_file_size_mb} MB or less.`)
      event.target.value = ''
      return
    }

    setFile(selectedFile)
  }

  async function handleUpload(event) {
    event.preventDefault()

    if (!file) {
      setError('Please choose a CSV file first.')
      return
    }

    setError('')
    setSuccess('')
    setUploadedDatasetId(null)
    setLoading(true)

    try {
      const data = await apiClient.uploadDataset(file)

      const details = [
        `Upload successful! Dataset ID: ${data.dataset_id}.`,
        `Rows: ${data.row_count?.toLocaleString?.() ?? data.row_count}.`
      ]
      if (data.column_count !== undefined && data.column_count !== null) {
        details.push(`Columns: ${data.column_count}.`)
      }
      if (data.sha256_hash) {
        details.push(`SHA-256: ${data.sha256_hash.slice(0, 12)}...`)
      }

      setSuccess(details.join(' '))
      setUploadedDatasetId(data.dataset_id)

      setFile(null)
      event.target.reset()

    } catch (err) {
      setError(
        err.message === 'Failed to fetch'
          ? 'Cannot connect to the backend. Please check that FastAPI is running.'
          : err.message
      )
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="upload-page">
      <header className="upload-header">
        <button className="back-button" onClick={onBack}>
          ← Back to Dashboard
        </button>
      </header>

      <main className="upload-container">
        <div className="upload-heading">
          <h1>Upload Dataset</h1>
          <p>
            Import a CSV file to begin duplicate detection and data
            quality analysis.
          </p>
        </div>

        <form className="upload-card" onSubmit={handleUpload}>
          <div className="upload-icon">⇧</div>

          <h2>Choose your dataset</h2>
          <p className="upload-description">
            Select a CSV file from your computer.
          </p>

          <label className="file-picker">
            Choose CSV File
            <input
              type="file"
              accept=".csv,text/csv"
              onChange={handleFileChange}
            />
          </label>

          <p className="file-hint">
            CSV format · Maximum file size: {uploadConfig.max_file_size_mb} MB · Maximum records: {uploadConfig.max_rows.toLocaleString()}
          </p>

          {file && (
            <div className="selected-file">
              <span>▤</span>
              <div>
                <strong>{file.name}</strong>
                <p>{(file.size / 1024).toFixed(1)} KB</p>
              </div>
            </div>
          )}

          {error && <p className="upload-error">{error}</p>}
          {success && <p className="upload-success">{success}</p>}

          {uploadedDatasetId && onViewDataset && (
            <div style={{ marginTop: '12px' }}>
              <button
                type="button"
                className="action-btn"
                onClick={() => onViewDataset(uploadedDatasetId)}
              >
                View Dataset Details & Preview →
              </button>
            </div>
          )}

          <button
            type="submit"
            className="upload-submit"
            disabled={!file || loading}
          >
            {loading ? 'Uploading...' : 'Upload Dataset'}
          </button>
        </form>
      </main>
    </div>
  )
}

export default UploadDataset
