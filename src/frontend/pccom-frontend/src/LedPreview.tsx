import { useId, useState } from 'react'
import { Eye, EyeOff, MonitorPlay, RotateCcw } from 'lucide-react'
import { MEDIA_TYPES, validMediaUrl } from './ledContent'

type Props = { uri: string | null; mediaType: string | null; caption: string }
type State = 'idle' | 'loading' | 'ready' | 'error'

export default function LedPreview(props: Props) {
  // Reset consent and unmount the player when the actual source changes.
  return <Preview key={JSON.stringify([props.uri, props.mediaType])} {...props} />
}

function Preview({ uri, mediaType, caption }: Props) {
  const [state, setState] = useState<State>('idle')
  const id = useId()
  const file = MEDIA_TYPES.find((m) => m.value === mediaType)
  const video = mediaType?.startsWith('video/')
  const problem = !uri
    ? 'Chưa có đường dẫn media.'
    : !validMediaUrl(uri)
      ? 'Cần đường dẫn HTTP hoặc HTTPS để xem trên trình duyệt.'
      : location.protocol === 'https:' && new URL(uri).protocol !== 'https:'
        ? 'Trang này chỉ xem trước media HTTPS.'
        : !file
          ? 'Định dạng này chưa được hỗ trợ.'
          : ''
  const mounted = state === 'loading' || state === 'ready'
  const Icon = mounted ? EyeOff : state === 'error' ? RotateCcw : Eye
  const load = () => setState('ready')
  const fail = () => setState('error')

  return (
    <figure className="preview-figure" aria-labelledby={id}>
      <figcaption className="preview-title">
        <span>
          <strong id={id}>{caption}</strong>
          <small className="block muted">{file?.label ?? 'Media'} · Khung LED 16∶9</small>
        </span>
        {!problem && (
          <button type="button" aria-describedby={id} onClick={() => setState(mounted ? 'idle' : 'loading')}>
            <Icon size={16} aria-hidden />
            {mounted ? 'Đóng xem trước' : state === 'error' ? 'Thử tải lại' : 'Tải bản xem trước'}
          </button>
        )}
      </figcaption>
      <div className="led-frame">
        {!mounted && (
          <div className="preview-placeholder">
            <MonitorPlay size={36} aria-hidden />
            <span className={state === 'error' ? 'bad' : 'muted'}>
              {problem ||
                (state === 'error'
                  ? 'Không tải được media. Kiểm tra liên kết, quyền truy cập và định dạng tệp.'
                  : 'Chọn “Tải bản xem trước” để mở tệp.')}
            </span>
          </div>
        )}
        {mounted &&
          uri &&
          (video ? (
            <video
              src={uri}
              aria-label={'Video LED · ' + caption}
              controls
              muted
              playsInline
              preload="metadata"
              onLoadedMetadata={load}
              onError={fail}
            />
          ) : (
            <img
              src={uri}
              alt={'Ảnh LED · ' + caption}
              referrerPolicy="no-referrer"
              onLoad={load}
              onError={fail}
            />
          ))}
        {state === 'loading' && <span className="loading-media">Đang tải…</span>}
      </div>
      <span className="sr-only" role="status">
        {state === 'error' ? 'Không tải được ' + caption : state === 'ready' ? 'Đã tải ' + caption : ''}
      </span>
    </figure>
  )
}
