export const videoExtensions = ['.mp4', '.avi', '.mov', '.mkv', '.wmv', '.flv', '.webm'] as const;
export const maxVideoBytes = 500 * 1024 ** 2;

export function validateVideo(file: Pick<File, 'name' | 'size'>): string | null {
  const name = file.name.toLowerCase();
  if (!videoExtensions.some(extension => name.endsWith(extension) && name.length > extension.length))
    return 'Choose an MP4, AVI, MOV, MKV, WMV, FLV, or WEBM video.';
  if (file.size === 0) return 'Choose a video that contains data.';
  if (file.size > maxVideoBytes) return 'The file exceeds the 500 MB upload limit.';
  return null;
}
