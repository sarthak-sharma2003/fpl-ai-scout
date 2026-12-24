/** The two colours each club is known by, keyed by the short name on its cards.
 * Colours only, no crests. A club missing here gets the plain green. */
const KITS: Record<string, [string, string]> = {
  ARS: ['#ef0107', '#f5f5f5'],
  AVL: ['#670e36', '#95bfe5'],
  BOU: ['#da291c', '#101010'],
  BRE: ['#e30613', '#f5f5f5'],
  BHA: ['#0057b8', '#f5f5f5'],
  CHE: ['#034694', '#f5f5f5'],
  COV: ['#59cbe8', '#1b365d'],
  CRY: ['#1b458f', '#c4122e'],
  EVE: ['#003399', '#f5f5f5'],
  FUL: ['#f0f0f0', '#101010'],
  HUL: ['#f18a01', '#101010'],
  IPS: ['#3a64a3', '#f5f5f5'],
  LEE: ['#f0f0f0', '#1d428a'],
  LIV: ['#c8102e', '#00b2a9'],
  MCI: ['#6cabdd', '#1c2c5b'],
  MUN: ['#da291c', '#ffe500'],
  NEW: ['#101010', '#f0f0f0'],
  NFO: ['#dd0000', '#f5f5f5'],
  SUN: ['#eb172b', '#f0f0f0'],
  TOT: ['#f0f0f0', '#132257'],
};

export const kitFor = (team: string | null): [string, string] =>
  KITS[team ?? ''] ?? ['#6f8f7d', '#21402f'];
