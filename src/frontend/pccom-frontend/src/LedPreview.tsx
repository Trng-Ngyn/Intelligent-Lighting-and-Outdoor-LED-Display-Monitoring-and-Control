import { useEffect, useState } from 'react'

/** Khung 16:9 mô phỏng màn hình LED để xem trước media (video/ảnh) từ đường dẫn do người dùng hoặc backend cung cấp. */
export default function LedPreview({ uri, mediaType, caption }: { uri: string | null; mediaType: string | null; caption?: string }) {
  const [failed, setFailed] = useState(false)
  useEffect(() => setFailed(false), [uri])
  const isVideo = !!mediaType && mediaType.startsWith('video/')
  const isImage = !!mediaType && mediaType.startsWith('image/')
  return (
    <figure className="preview-figure">
      <div className="led-frame">
        {!uri && <span className="muted">Chưa có đường dẫn để xem trước</span>}
        {uri && failed && <span className="bad">Không tải được media. Kiểm tra đường dẫn, https và quyền truy cập (CORS).</span>}
        {uri && !failed && isVideo && <video src={uri} controls muted playsInline preload="metadata" onError={() => setFailed(true)} />}
        {uri && !failed && isImage && <img src={uri} alt="Xem trước nội dung LED" onError={() => setFailed(true)} />}
        {uri && !failed && !isVideo && !isImage && <span className="muted">Không xem trước được định dạng {mediaType ?? 'không rõ'}</span>}
      </div>
      {caption && <figcaption className="muted">{caption}</figcaption>}
    </figure>
  )
}
