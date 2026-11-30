#!/usr/bin/env node
/**
 * Validate the compact curated candidate against its manifest and game schema.
 * This checks structure and obvious defects; it cannot certify semantic quality.
 */
import fs from 'node:fs'
import path from 'node:path'

const root = path.resolve('rebuild/curated')
const manifestPath = path.join(root, 'dictionary.json')
const errors = []
const add = (file, word, issue) => errors.push(`${file}: ${word}: ${issue}`)
const norm = s => String(s ?? '').normalize('NFKC').toLowerCase().trim()
const tokens = s => norm(s).match(/[a-z]+(?:'[a-z]+)?/g) ?? []
const allowedPos = new Set(['noun', 'verb', 'adjective', 'adverb'])
const seenWords = new Set()
const seenIds = new Set()
let total = 0

let manifest
try { manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8')) }
catch (e) { console.error('Manifest JSON error:', e.message); process.exit(1) }
if (!manifest || manifest.status !== 'curated-candidate-not-production') add('dictionary.json','-','unexpected release status')
if (!manifest.difficulties || Object.keys(manifest.difficulties).sort().join(',') !== '1,2,3') add('dictionary.json','-','must define difficulties 1, 2, and 3')

for (const d of [1,2,3]) {
  const config = manifest.difficulties?.[String(d)]
  if (!config || !Array.isArray(config.files)) { add('dictionary.json',String(d),'missing shard list'); continue }
  let difficultyCount = 0
  for (const item of config.files) {
    const file = path.join(root, item.file)
    let rows
    try { rows = JSON.parse(fs.readFileSync(file, 'utf8')) }
    catch (e) { add(item.file,'-',`invalid JSON: ${e.message}`); continue }
    if (!Array.isArray(rows)) { add(item.file,'-','shard must be an array'); continue }
    if (rows.length !== item.count) add(item.file,'-',`manifest count ${item.count} differs from actual ${rows.length}`)
    for (const entry of rows) {
      total++; difficultyCount++
      const word = norm(entry?.word)
      if (!/^[a-z]+(?:-[a-z]+)*$/.test(word)) add(item.file,word||'-','invalid headword')
      if (seenWords.has(word)) add(item.file,word,'duplicate headword across curated shards')
      seenWords.add(word)
      if (entry.normalizedAnswer !== String(entry.word).toUpperCase()) add(item.file,word,'normalizedAnswer mismatch')
      if (!Array.isArray(entry.spellingVariants)) add(item.file,word,'spellingVariants must be an array')
      if (!Array.isArray(entry.senses) || entry.senses.length !== 1) { add(item.file,word,'each curated headword must have exactly one selected sense'); continue }
      for (const sense of entry.senses) {
        if (!sense.id || seenIds.has(sense.id)) add(item.file,word,'missing or duplicate sense id')
        seenIds.add(sense.id)
        if (!allowedPos.has(sense.partOfSpeech)) add(item.file,word,'invalid part of speech')
        if (sense.difficulty !== d) add(item.file,word,'sense difficulty does not match shard')
        const definition = String(sense.definition ?? '').trim()
        if (definition.length < 20 || definition.split(/\\s+/).length < 4) add(item.file,word,'definition too short')
        const defTokens = tokens(definition)
        const forms = new Set([word, word+'s', word+'es', word+'ed', word+'ing', word+'d'])
        if (defTokens.some(t => forms.has(t))) add(item.file,word,'definition repeats headword or simple inflection')
        if (!Array.isArray(sense.acceptedAnswers) || !sense.acceptedAnswers.includes(word)) add(item.file,word,'acceptedAnswers must include canonical headword')
        const answers = (sense.acceptedAnswers ?? []).map(norm)
        if (new Set(answers).size !== answers.length) add(item.file,word,'duplicate accepted answer')
        if (answers.some(a => !/^[a-z]+(?:-[a-z]+)*$/.test(a))) add(item.file,word,'accepted answer is not a plain word')
        const variants = (entry.spellingVariants ?? []).map(norm)
        if (new Set(variants).size !== variants.length || variants.includes(word)) add(item.file,word,'duplicate or redundant spelling variant')
        if (variants.some(v => !/^[a-z]+(?:-[a-z]+)*$/.test(v))) add(item.file,word,'invalid spelling variant')
        if (/(?:surname|family name|fictional character|brand of|company called|capital of|city of|abbreviation|acronym|initialism)/i.test(definition)) add(item.file,word,'possible named entity or abbreviation clue')
      }
    }
  }
  if (difficultyCount !== config.count) add('dictionary.json',String(d),'difficulty total does not match manifest')
}
if (total !== Object.values(manifest.difficulties ?? {}).reduce((n,x)=>n+(x?.count ?? 0),0)) add('dictionary.json','-','manifest grand total mismatch')
console.log(`Checked ${total} curated headwords across 3 difficulty levels; found ${errors.length} issue(s).`)
for (const e of errors) console.log(e)
if (errors.length) process.exitCode = 1
