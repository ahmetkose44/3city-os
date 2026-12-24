/** Yol olayı türleri: ad (İngilizce kaynak) ve harita rengi */
export const ROAD_EVENT: Record<string, [string, string]> = {
  crash: ['Crash', '#ff4d5e'], incident: ['Incident', '#ff8a3d'], closure: ['Road closed', '#d65cff'], lane: ['Lane closed', '#a98bff'],
  roadwork: ['Roadwork', '#fbb315'], event: ['Special event', '#5C93F5'],
}
