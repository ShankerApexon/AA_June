const { MongoClient } = require('mongodb')

const url = 'mongodb://parivartakgenaimongodb:BC5YBDondXYt7NBG7n6nxr3xWT6ukRU5809gG9HBuBMCyHkx6SosKyDVZmMxWqdW7alS2SQL2dSgACDbmjIiHw==@parivartakgenaimongodb.mongo.cosmos.azure.com:10255/?ssl=true&replicaSet=globaldb&retrywrites=false&maxIdleTimeMS=120000&appName=@parivartakgenaimongodb@'
const dbName = 'GenAI'

async function connectToMongoDB () {
  const client = new MongoClient(url)
  await client.connect()
  const db = client.db(dbName)
  return { client, db }
}

async function isEmailPresent (emailToCheck, db, collectionName) {
  const collection = db.collection(collectionName)
  const query = { Email: emailToCheck }
  const result = await collection.findOne(query)
  return result !== null
}

async function addOrUpdateData (email, name, value, db) {
  const collection = db.collection('TestCases')
  const query = { Email: email }
  const update = { $set: { [name]: value } }
  const options = { upsert: true }

  await collection.updateOne(query, update, options)
}

async function fetchDataByName (email, name, db) {
  const collection = db.collection('TestCases')
  const query = { Email: email }
  const result = await collection.findOne(query)
  return result
}

async function addOrUpdateDataField (email, name, fieldName, collect, db) {
  const collection = db.collection(collect)
  const query = { Email: email }

  // Check if the document with the given Email already exists
  const existingDocument = await collection.findOne(query)

  if (existingDocument) {
    // Check if the fieldName field exists as an array
    if (Array.isArray(existingDocument[fieldName])) {
      // Check if the name is already in the array
      const namesArray = existingDocument[fieldName]
      if (!namesArray.includes(name)) {
        namesArray.push(name)
        const fieldUpdate = { $set: { [fieldName]: namesArray } }
        await collection.updateOne(query, fieldUpdate)
      }
    } else {
      // Create an array with the name
      const fieldUpdate = { $set: { [fieldName]: [name] } }
      await collection.updateOne(query, fieldUpdate)
    }
  } else {
    // If the document doesn't exist, create it with the fieldName as an array with the name
    const newDocument = {
      Email: email,
      [fieldName]: [name]
    }
    await collection.insertOne(newDocument)
  }
}

module.exports = {
  connectToMongoDB,
  isEmailPresent,
  addOrUpdateData,
  fetchDataByName,
  addOrUpdateDataField
}
