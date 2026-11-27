const rawBaseUrl =
  import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, '')

export function buildApiUrl(path) {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`
  return `${API_BASE_URL}${normalizedPath}`
}

function extractErrorMessage(data, fallbackMessage) {
  if (data && typeof data === 'object' && 'detail' in data) {
    if (typeof data.detail === 'string') {
      return data.detail
    }
    return JSON.stringify(data.detail)
  }

  if (typeof data === 'string' && data.trim()) {
    return data
  }

  return fallbackMessage
}

export async function apiRequest(path, options = {}) {
  const {
    body,
    headers = {},
    fallbackError = 'Request failed.',
    ...restOptions
  } = options

  const isFormData =
    typeof FormData !== 'undefined' && body instanceof FormData
  const isJsonBody =
    body !== undefined &&
    body !== null &&
    !isFormData &&
    typeof body !== 'string' &&
    !(body instanceof Blob)

  const requestHeaders = isJsonBody
    ? { 'Content-Type': 'application/json', ...headers }
    : headers

  const response = await fetch(buildApiUrl(path), {
    credentials: 'include',
    ...restOptions,
    headers: requestHeaders,
    body: isJsonBody ? JSON.stringify(body) : body
  })

  const contentType = response.headers.get('content-type') || ''
  let data = null

  if (response.status !== 204) {
    if (contentType.includes('application/json')) {
      data = await response.json()
    } else {
      data = await response.text()
    }
  }

  if (!response.ok) {
    const error = new Error(extractErrorMessage(data, fallbackError))
    error.status = response.status
    error.data = data
    throw error
  }

  return data
}

export const apiClient = {
  getDatasets: () =>
    apiRequest('/datasets', { fallbackError: 'Failed to load datasets.' }),

  getDatasetDuplicateCounts: () =>
    apiRequest('/datasets/duplicate-counts', {
      fallbackError: 'Failed to fetch duplicate counts'
    }),

  getDashboardStats: () =>
    apiRequest('/dashboard/stats', {
      fallbackError: 'Failed to fetch dashboard statistics'
    }),

  uploadDataset: (file) => {
    const formData = new FormData()
    formData.append('file', file)
    return apiRequest('/datasets/upload', {
      method: 'POST',
      body: formData,
      fallbackError: 'Dataset upload failed.'
    })
  },

  detectDuplicates: (datasetId) =>
    apiRequest(`/datasets/${datasetId}/detect-duplicates`, {
      method: 'POST',
      fallbackError: 'Duplicate detection failed.'
    }),

  diagnoseDuplicateGroup: (groupId) =>
    apiRequest(`/duplicate-groups/${groupId}/diagnose`, {
      method: 'POST',
      fallbackError: 'Unable to diagnose duplicate records.'
    }),

  repairDuplicateGroup: (groupId) =>
    apiRequest(`/duplicate-groups/${groupId}/repair`, {
      method: 'POST',
      fallbackError:
        'Diagnostics completed, but repair suggestions could not be loaded.'
    }),

  approveDiagnostic: (diagnosticId, approvedValue) =>
    apiRequest(
      `/diagnostics/${diagnosticId}/approve?approved_value=${encodeURIComponent(approvedValue)}`,
      {
        method: 'PUT',
        fallbackError: 'Unable to approve this repair.'
      }
    ),

  mergeDuplicateGroup: (groupId) =>
    apiRequest(`/duplicate-groups/${groupId}/merge`, {
      method: 'POST',
      fallbackError: 'Safe merge validation failed.'
    }),

  generateCleanedDataset: (datasetId) =>
    apiRequest(`/datasets/${datasetId}/generate-cleaned`, {
      method: 'POST',
      fallbackError: 'Cleaned dataset generation failed.'
    }),

  getMergeResults: (datasetId) =>
    apiRequest(`/datasets/${datasetId}/merge-results`, {
      fallbackError: 'Failed to fetch merge results'
    }),

  getProcessingHistory: (datasetId) =>
    apiRequest(`/datasets/${datasetId}/processing-history`, {
      fallbackError: 'Failed to fetch processing history.'
    }),

  getQualityReport: (datasetId) =>
    apiRequest(`/datasets/${datasetId}/quality-report`, {
      fallbackError: 'Failed to generate quality report.'
    }),

  getQualityRecords: (datasetId) =>
    apiRequest(`/datasets/${datasetId}/quality-records`, {
      fallbackError: 'Failed to retrieve dataset records.'
    }),

  updateQualityRecord: (datasetId, rowIndex, values) =>
    apiRequest(`/datasets/${datasetId}/quality-records/${rowIndex}`, {
      method: 'PUT',
      body: { values },
      fallbackError: 'Failed to save corrections.'
    }),

  getCleanedDownloadUrl: (datasetId) =>
    buildApiUrl(`/datasets/${datasetId}/download-cleaned`),

  getQualityReportPdfUrl: (datasetId) =>
    buildApiUrl(`/datasets/${datasetId}/quality-report/pdf`),

  getQualityCsvDownloadUrl: (datasetId) =>
    buildApiUrl(`/datasets/${datasetId}/download-quality-csv`)
}
