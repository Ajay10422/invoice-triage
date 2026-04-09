@description('Base name for all resources (alphanumeric, max 12 chars)')
param baseName string = 'invoicetriage'

@description('Azure region for all resources')
param location string = resourceGroup().location

@description('Environment tag')
@allowed(['dev', 'prod'])
param environment string = 'dev'

// ---------------------------------------------------------------------------
// Storage Account (Blob + Table)
// ---------------------------------------------------------------------------
module storage 'modules/storage.bicep' = {
  name: 'storage'
  params: {
    storageAccountName: '${baseName}${environment}sa'
    location: location
  }
}

// ---------------------------------------------------------------------------
// Service Bus
// ---------------------------------------------------------------------------
module servicebus 'modules/servicebus.bicep' = {
  name: 'servicebus'
  params: {
    namespaceName: '${baseName}-${environment}-bus'
    location: location
    topicName: 'etl-pipeline'
    subscriptions: ['extract', 'transform', 'validate', 'save', 'charts']
  }
}

// ---------------------------------------------------------------------------
// Azure AI Search
// ---------------------------------------------------------------------------
module search 'modules/search.bicep' = {
  name: 'search'
  params: {
    searchServiceName: '${baseName}-${environment}-search'
    location: location
  }
}

// ---------------------------------------------------------------------------
// Application Insights + Log Analytics
// ---------------------------------------------------------------------------
module appinsights 'modules/appinsights.bicep' = {
  name: 'appinsights'
  params: {
    appInsightsName: '${baseName}-${environment}-ai'
    location: location
  }
}

// ---------------------------------------------------------------------------
// Key Vault
// ---------------------------------------------------------------------------
module keyvault 'modules/keyvault.bicep' = {
  name: 'keyvault'
  params: {
    vaultName: '${baseName}-${environment}-kv'
    location: location
  }
}

// ---------------------------------------------------------------------------
// Function Apps (one per agent)
// ---------------------------------------------------------------------------
module functions 'modules/functions.bicep' = {
  name: 'functions'
  params: {
    baseName: baseName
    environment: environment
    location: location
    storageAccountName: storage.outputs.storageAccountName
    storageConnectionString: storage.outputs.connectionString
    serviceBusConnectionString: servicebus.outputs.connectionString
    openAiEndpoint: ''         // Set post-deploy in Key Vault
    searchEndpoint: search.outputs.endpoint
    appInsightsConnectionString: appinsights.outputs.connectionString
  }
}

// ---------------------------------------------------------------------------
// Outputs
// ---------------------------------------------------------------------------
output storageAccountName string = storage.outputs.storageAccountName
output serviceBusNamespace string = servicebus.outputs.namespaceFqdn
output searchEndpoint string = search.outputs.endpoint
output keyVaultUrl string = keyvault.outputs.vaultUri
output appInsightsConnectionString string = appinsights.outputs.connectionString
