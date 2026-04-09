param namespaceName string
param location string
param topicName string
param subscriptions array

resource namespace 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' = {
  name: namespaceName
  location: location
  sku: { name: 'Standard', tier: 'Standard' }
}

resource topic 'Microsoft.ServiceBus/namespaces/topics@2022-10-01-preview' = {
  parent: namespace
  name: topicName
  properties: {
    defaultMessageTimeToLive: 'P1D'
    requiresDuplicateDetection: false
  }
}

resource subscriptionResources 'Microsoft.ServiceBus/namespaces/topics/subscriptions@2022-10-01-preview' = [for sub in subscriptions: {
  parent: topic
  name: sub
  properties: {
    lockDuration: 'PT5M'
    maxDeliveryCount: 3
    deadLetteringOnMessageExpiration: true
  }
}]

// SQL filter on each subscription: only receive messages targeting that agent
resource sqlFilters 'Microsoft.ServiceBus/namespaces/topics/subscriptions/rules@2022-10-01-preview' = [for sub in subscriptions: {
  name: '${namespaceName}/${topicName}/${sub}/AgentTargetFilter'
  properties: {
    filterType: 'SqlFilter'
    sqlFilter: {
      sqlExpression: 'AgentTarget = \'${sub}\''
    }
  }
  dependsOn: [subscriptionResources]
}]

resource sendListenAuthRule 'Microsoft.ServiceBus/namespaces/AuthorizationRules@2022-10-01-preview' = {
  parent: namespace
  name: 'PipelineAgents'
  properties: {
    rights: ['Send', 'Listen', 'Manage']
  }
}

output namespaceFqdn string = '${namespace.name}.servicebus.windows.net'
output connectionString string = listKeys(sendListenAuthRule.id, sendListenAuthRule.apiVersion).primaryConnectionString
