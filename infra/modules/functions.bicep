param baseName string
param environment string
param location string
param storageAccountName string
param storageConnectionString string
param serviceBusConnectionString string
param openAiEndpoint string
param searchEndpoint string
param appInsightsConnectionString string

var agents = ['trigger', 'extract', 'transform', 'validate', 'save', 'chart', 'status']

resource hostingPlan 'Microsoft.Web/serverfarms@2022-09-01' = {
  name: '${baseName}-${environment}-plan'
  location: location
  sku: { name: 'Y1', tier: 'Dynamic' }
  properties: { reserved: true }  // Linux
}

resource functionApps 'Microsoft.Web/sites@2022-09-01' = [for agent in agents: {
  name: '${baseName}-${environment}-${agent}'
  location: location
  kind: 'functionapp,linux'
  identity: { type: 'SystemAssigned' }
  properties: {
    serverFarmId: hostingPlan.id
    siteConfig: {
      pythonVersion: '3.11'
      linuxFxVersion: 'Python|3.11'
      appSettings: [
        { name: 'AzureWebJobsStorage', value: storageConnectionString }
        { name: 'FUNCTIONS_EXTENSION_VERSION', value: '~4' }
        { name: 'FUNCTIONS_WORKER_RUNTIME', value: 'python' }
        { name: 'STORAGE_ACCOUNT_NAME', value: storageAccountName }
        { name: 'STORAGE_CONNECTION_STRING', value: storageConnectionString }
        { name: 'UPLOADS_CONTAINER', value: 'uploads' }
        { name: 'PROCESSED_CONTAINER', value: 'processed' }
        { name: 'CHARTS_CONTAINER', value: 'charts' }
        { name: 'SERVICEBUS_CONNECTION_STRING', value: serviceBusConnectionString }
        { name: 'SERVICEBUS_NAMESPACE', value: '${baseName}-${environment}-sb' }
        { name: 'SERVICEBUS_TOPIC', value: 'etl-pipeline' }
        { name: 'AZURE_OPENAI_ENDPOINT', value: openAiEndpoint }
        { name: 'AZURE_OPENAI_DEPLOYMENT', value: 'gpt-4o-mini' }
        { name: 'AZURE_OPENAI_API_VERSION', value: '2024-08-01-preview' }
        { name: 'AZURE_SEARCH_ENDPOINT', value: searchEndpoint }
        { name: 'AZURE_SEARCH_INDEX', value: 'invoices' }
        { name: 'TABLE_NAME', value: 'pipelinruns' }
        { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appInsightsConnectionString }
        { name: 'VALIDATION_PASS_THRESHOLD', value: '0.80' }
        { name: 'MAX_SAMPLE_ROWS', value: '10' }
        { name: 'CHART_SAS_EXPIRY_HOURS', value: '1' }
      ]
    }
  }
}]
