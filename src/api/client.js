const defaultBaseUrl = import.meta.env.DEV
  ? '/api'
  : typeof window !== 'undefined'
    ? `http://${window.location.hostname}:8000`
    : 'http://127.0.0.1:8000'

const rawBaseUrl = import.meta.env.VITE_API_BASE_URL || defaultBaseUrl

export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, '')

let csrfToken = null
let unauthorizedHandler = null

export function setCsrfToken(token) {
  csrfToken = token || null
}

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = typeof handler === 'function' ? handler : null
}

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
    skipUnauthorizedHandler = false,
    ...restOptions
  } = options

  const method = (restOptions.method || 'GET').toUpperCase()
  const isStateChanging = !['GET', 'HEAD', 'OPTIONS'].includes(method)

  const isFormData =
    typeof FormData !== 'undefined' && body instanceof FormData
  const isJsonBody =
    body !== undefined &&
    body !== null &&
    !isFormData &&
    typeof body !== 'string' &&
    !(body instanceof Blob)

  const requestHeaders = {
    ...(isJsonBody ? { 'Content-Type': 'application/json' } : {}),
    ...(isStateChanging && csrfToken ? { 'X-CSRF-Token': csrfToken } : {}),
    ...headers
  }

  const response = await fetch(buildApiUrl(path), {
    credentials: 'include',
    ...restOptions,
    method,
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
    if (response.status === 401 && !skipUnauthorizedHandler && unauthorizedHandler) {
      setCsrfToken(null)
      unauthorizedHandler()
    }
    const error = new Error(extractErrorMessage(data, fallbackError))
    error.status = response.status
    error.data = data
    throw error
  }

  return data
}

export const apiClient = {
  register: async ({ full_name, email, password }) => {
    const data = await apiRequest('/auth/register', {
      method: 'POST',
      body: { full_name, email, password },
      fallbackError: 'Account creation failed.',
      skipUnauthorizedHandler: true
    })
    setCsrfToken(data?.user?.csrf_token)
    return data
  },

  login: async ({ email, password, remember_me = false }) => {
    const data = await apiRequest('/auth/login', {
      method: 'POST',
      body: { email, password, remember_me },
      fallbackError: 'Sign in failed.',
      skipUnauthorizedHandler: true
    })
    setCsrfToken(data?.user?.csrf_token)
    return data
  },

  logout: async () => {
    try {
      return await apiRequest('/auth/logout', {
        method: 'POST',
        fallbackError: 'Logout failed.',
        skipUnauthorizedHandler: true
      })
    } finally {
      setCsrfToken(null)
    }
  },

  getCurrentUser: async () => {
    const data = await apiRequest('/auth/me', {
      fallbackError: 'Not authenticated',
      skipUnauthorizedHandler: true
    })
    setCsrfToken(data?.user?.csrf_token)
    return data
  },

  changePassword: async ({ current_password, new_password }) => {
    const data = await apiRequest('/auth/change-password', {
      method: 'POST',
      body: { current_password, new_password },
      fallbackError: 'Password change failed.'
    })
    setCsrfToken(data?.user?.csrf_token)
    return data
  },

  getDatasets: () =>
    apiRequest('/datasets', { fallbackError: 'Failed to load datasets.' }),

  getDatasetsPaginated: ({
    page = 1,
    pageSize = 10,
    search = '',
    status = '',
    sortBy = 'created_at',
    sortDir = 'desc'
  } = {}) => {
    const params = new URLSearchParams({
      paginated: 'true',
      page: String(page),
      page_size: String(pageSize),
      search,
      status,
      sort_by: sortBy,
      sort_dir: sortDir
    })
    return apiRequest(`/datasets?${params.toString()}`, {
      fallbackError: 'Failed to load datasets.'
    })
  },

  getDatasetDetail: (datasetId) =>
    apiRequest(`/datasets/${datasetId}`, {
      fallbackError: 'Failed to load dataset details.'
    }),

  getDatasetPreview: (
    datasetId,
    { page = 1, pageSize = 25, search = '' } = {}
  ) => {
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize),
      search
    })
    return apiRequest(`/datasets/${datasetId}/preview?${params.toString()}`, {
      fallbackError: 'Failed to load dataset preview.'
    })
  },

  getDatasetDuplicateCounts: () =>
    apiRequest('/datasets/duplicate-counts', {
      fallbackError: 'Failed to fetch duplicate counts'
    }),

  getDashboardStats: () =>
    apiRequest('/dashboard/stats', {
      fallbackError: 'Failed to fetch dashboard statistics'
    }),

  getUploadConfig: () =>
    apiRequest('/datasets/upload-config', {
      fallbackError: 'Failed to fetch upload configuration.'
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
