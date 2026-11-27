
import { useEffect, useState } from "react";

function MergeResults({ datasetId, onBack }) {
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(Boolean(datasetId));
  const [error, setError] = useState("");

  useEffect(() => {
    if (!datasetId) {
      return;
    }

    let cancelled = false;

    const fetchMergeResults = async () => {
      try {
        const response = await fetch(
          `http://127.0.0.1:8000/datasets/${datasetId}/merge-results`
        );

        const data = await response.json();

        if (!response.ok) {
          throw new Error(data.detail || "Failed to fetch merge results");
        }

        if (cancelled) return;

        if (!data.results || data.results.length === 0) {
          setResult(null);
          setError("");
          return;
        }

        // Latest merge operation
        setResult(data.results[0]);
        setError("");
      } catch (err) {
        if (!cancelled) {
          setError(err.message);
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };

    fetchMergeResults();

    return () => {
      cancelled = true;
    };
  }, [datasetId]);

  const effectiveError = !datasetId
    ? "No dataset selected. Please select a dataset first."
    : error;
  const effectiveLoading = Boolean(datasetId) && loading;

  if (effectiveLoading) {
    return (
      <div className="module-page">
        <p>Loading merge results...</p>
      </div>
    );
  }

  if (effectiveError) {
    return (
      <div className="module-page">
        <button className="back-button" onClick={onBack}>
          ← Safe Data Merge
        </button>
        <p className="error-message">{effectiveError}</p>
      </div>
    );
  }

  if (!result) {
    return (
      <div className="module-page">
        <button className="back-button" onClick={onBack}>
          ← Safe Data Merge
        </button>
        <h2>No merge results found</h2>
        <p>Complete a safe merge to view the results here.</p>
      </div>
    );
  }

  const downloadUrl =
    `http://127.0.0.1:8000/datasets/${datasetId}/download-cleaned`;

  return (
    <div className="module-page">

      {/* Header */}
      <div className="module-header">
        <button className="back-button" onClick={onBack}>
          ← Safe Data Merge
        </button>

        <div>
          <h1>Merge Results</h1>
          <p>Review the results of the completed safe data merge.</p>
        </div>
      </div>

      {/* Success Message */}
      <div className="merge-result-success">
        <div className="merge-result-icon">✓</div>

        <div>
          <h2>Merge Completed Successfully</h2>
          <p>
            Duplicate records were processed and the cleaned dataset
            was generated successfully.
          </p>
        </div>
      </div>

      {/* Summary */}
      <div className="detection-summary">

        <div className="summary-card">
          <span>Dataset ID</span>
          <strong>{datasetId}</strong>
        </div>

        <div className="summary-card">
          <span>Records Before</span>
          <strong>{result.total_records}</strong>
        </div>

        <div className="summary-card">
          <span>Duplicates Removed</span>
          <strong>{result.duplicates_removed}</strong>
        </div>

        <div className="summary-card">
          <span>Final Records</span>
          <strong>{result.merged_records}</strong>
        </div>

      </div>

      {/* Merge Details */}
      <div className="dataset-card">

        <div className="dataset-title">
          <div>
            <h2>Merge Summary</h2>
            <p className="table-subtitle">
              Actual merge information retrieved from the backend.
            </p>
          </div>
        </div>

        <div className="merge-result-details">

          <div className="result-detail-row">
            <span>Merge Result ID</span>
            <strong>{result.id}</strong>
          </div>

          <div className="result-detail-row">
            <span>Processing Job ID</span>
            <strong>{result.job_id}</strong>
          </div>

          <div className="result-detail-row">
            <span>Total Original Records</span>
            <strong>{result.total_records}</strong>
          </div>

          <div className="result-detail-row">
            <span>Final Records</span>
            <strong>{result.merged_records}</strong>
          </div>

          <div className="result-detail-row">
            <span>Duplicates Removed</span>
            <strong>{result.duplicates_removed}</strong>
          </div>

          <div className="result-detail-row">
            <span>Merge Status</span>
            <span className="status processed">
              ✓ {result.status}
            </span>
          </div>

          <div className="result-detail-row">
            <span>Completed At</span>
            <strong>
              {result.created_at
                ? new Date(result.created_at).toLocaleString()
                : "N/A"}
            </strong>
          </div>

        </div>

      </div>

      {/* Download Cleaned Dataset */}
      <div className="dataset-card">
        <h2>Final Cleaned Dataset</h2>

        <p className="table-subtitle">
          Download the CSV file generated after duplicate removal
          and safe merging.
        </p>

        <a
          href={downloadUrl}
          className="primary-button"
          download
        >
          ↓ Download Cleaned Dataset
        </a>

        <p className="table-subtitle">
          File: cleaned_dataset_{datasetId}.csv
        </p>
      </div>

      <div className="detection-footer">
        Showing actual merge results from the backend database.
      </div>

    </div>
  );
}

export default MergeResults;
