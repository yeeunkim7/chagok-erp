import React, { useRef, useState } from 'react';
import { Text, View } from 'react-native';
import { ApiError } from './api';
import { CommandKey } from './commands';
import { createCommand } from './forms';
import { failText, invoiceDetail, ledger, usage, useLoad, type Workspace, type LedgerItem } from './data';
import { dateLabel, koreaToday, money, validAmount } from './format';
import { addLine, allocationPayload, canConfirm, evidenceText, presenceText, rangePayload, reviewSignature, type Allocation, type AllocationLine, type Review, type Run, type RunSummary } from './matching';
import { StaleSession } from './session';
import type { InvoiceBalance, Page, Payment, PaymentBalance, Usage } from './types';
import { Button, Empty, Field, Heading, Loading, Notice, QueryError, s } from './ui';

type CancelMemory = Record<string, { command: CommandKey; reason: string }>;
type Props = { w: Workspace; refresh: number; busyChange(value: boolean): void; changed(): void };
export function MatchingScreen(props: Props) {
  if (props.w.sample) return <><Heading eyebrow="읽기 전용 샘플" title="입금 연결" subtitle="실제 사업장에서 후보를 검토하고 직접 연결할 수 있어요." /><Notice>샘플에서는 찾기·연결·취소를 할 수 없어요.</Notice></>;
  return <LiveMatching {...props} />;
}
function LiveMatching({ w, refresh, busyChange, changed }: Props) {
  const [section, setSection] = useState<'review' | 'history'>('review');
  const [from, setFrom] = useState(koreaToday()), [to, setTo] = useState(koreaToday());
  const [run, setRun] = useState<Run | null>(null), [runPage, setRunPage] = useState(0), [revision, setRevision] = useState(0);
  const [lines, setLines] = useState<AllocationLine[]>([]), [reason, setReason] = useState(''), [review, setReview] = useState<Review | null>(null);
  const [labels, setLabels] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false), [reading, setReading] = useState(false), [error, setError] = useState(''), [notice, setNotice] = useState('');
  const [limitUsage, setLimitUsage] = useState<Usage | null>(null), [result, setResult] = useState<string | null>(null);
  const [manual, setManual] = useState(false);
  const locked = useRef(false), readEpoch = useRef(0);
  const commands = useRef({ run: createCommand(), confirm: createCommand() });
  const cancellations = useRef<CancelMemory>({});
  const mutationChange = (value: boolean) => { setBusy(value); busyChange(value); };
  const uq = useLoad(() => usage(w), [refresh, revision]);
  const rq = useLoad(() => w.api.request<Page<RunSummary>>(`${w.prefix}/matching-runs?page=${runPage}&size=5`), [runPage, refresh, revision]);
  const displayedUsage = limitUsage ?? uq.data;
  const edit = (next: AllocationLine[]) => { readEpoch.current++; setLines(next); setReview(null); setError(''); };
  const remember = (paymentId: string, payment: string, invoiceId: string, invoice: string) => setLabels(v => ({ ...v, [`p:${paymentId}`]: payment, [`i:${invoiceId}`]: invoice }));
  const append = (line: AllocationLine, payment: string, invoice: string) => {
    try { edit(addLine(lines, line)); remember(line.paymentId, payment, line.invoiceId, invoice); setNotice('초안에 담았어요.'); } catch (e) { setError(failText(e)); }
  };
  async function openRun(id: string) {
    setReading(true); setError('');
    try { setRun(await w.api.request<Run>(`${w.prefix}/matching-runs/${id}`)); }
    catch (e) { if (!(e instanceof StaleSession)) setError(failText(e)); }
    finally { setReading(false); }
  }
  async function generate() {
    if (locked.current || reading) return;
    let body; try { body = rangePayload(from, to); } catch (e) { setError(failText(e)); return; }
    locked.current = true; setBusy(true); busyChange(true); setError(''); setNotice('');
    try {
      const value = await w.api.request<Run>(`${w.prefix}/matching-runs`, { method: 'POST', body, key: commands.current.run.forPayload(body) });
      commands.current.run.succeeded(); setRun(value); setLimitUsage(null); setRevision(v => v + 1); changed(); setNotice('후보를 찾았어요. 아직 연결되지 않았어요.');
    } catch (e) {
      if (e instanceof StaleSession) return;
      if (e instanceof ApiError && e.usage) setLimitUsage(e.usage);
      setError(`${failText(e)}${uncertain(e) ? ' 저장됐을 수도 있어요. 내용을 바꾸지 말고 다시 눌러 주세요.' : ''}`); setRevision(v => v + 1);
    } finally { locked.current = false; setBusy(false); busyChange(false); }
  }
  async function preview() {
    if (locked.current || reading) return;
    let body; try { body = allocationPayload(lines, reason); } catch (e) { setError(failText(e)); return; }
    const epoch = ++readEpoch.current; setReading(true); setReview(null); setError('');
    try {
      const values = await Promise.all(body.lines.map(async line => {
        const [payment, invoice] = await Promise.all([w.api.request<PaymentBalance>(`${w.prefix}/payments/${line.paymentId}/balance`), w.api.request<InvoiceBalance>(`${w.prefix}/invoices/${line.invoiceId}/balance?asOf=${koreaToday()}`)]);
        return { line, payment, invoice };
      }));
      if (epoch === readEpoch.current) setReview({ signature: reviewSignature(body), lines: values, checkedAt: new Date().toISOString() });
    } catch (e) { if (!(e instanceof StaleSession)) setError(failText(e)); }
    finally { setReading(false); }
  }
  async function confirm() {
    if (locked.current) return;
    let body; try { body = allocationPayload(lines, reason); } catch (e) { setError(failText(e)); return; }
    if (!canConfirm(body, review)) { setError('잔액을 다시 확인해 주세요.'); return; }
    locked.current = true; setBusy(true); busyChange(true); setError(''); setNotice('');
    try {
      const value = await w.api.request<Allocation>(`${w.prefix}/allocations`, { method: 'POST', body, key: commands.current.confirm.forPayload(body) });
      commands.current.confirm.succeeded(); setResult(value.id); setLines([]); setReason(''); setReview(null); setRevision(v => v + 1); changed();
      setNotice('연결을 확정했어요.');
    } catch (e) {
      if (e instanceof StaleSession) return;
      setReview(null); setError(`${failText(e)}${uncertain(e) ? ' 이미 저장됐을 수도 있어요. 초안을 바꾸지 말고 잔액 확인 후 다시 확정해 주세요.' : ' 초안은 그대로예요. 잔액을 다시 확인해 주세요.'}`);
    } finally { locked.current = false; setBusy(false); busyChange(false); }
  }
  return <><Heading title="입금 연결" subtitle="후보는 제안일 뿐이고, 연결은 직접 확정해요." />
    <View style={s.row}><Button title="연결하기" secondary={section !== 'review'} disabled={busy} onPress={() => setSection('review')} /><Button title="연결 이력" secondary={section !== 'history'} disabled={busy} onPress={() => setSection('history')} /></View>
    {error ? <Notice error>{error}</Notice> : null}{notice ? <Notice>{notice}</Notice> : null}
    <View style={{ display: section === 'history' ? 'flex' : 'none', gap: 28 }}><History w={w} refresh={refresh + revision} busyChange={mutationChange} changed={changed} cancellations={cancellations.current} /></View><View style={{ display: section === 'review' ? 'flex' : 'none', gap: 28 }}>
      <View style={[s.surface, s.gap]}><Text style={s.sectionTitle}>후보 찾기</Text>{displayedUsage ? <UsageView value={displayedUsage} /> : uq.error ? <QueryError text={uq.error} retry={uq.retry} /> : <Loading />}
        <Field label="입금 시작일" value={from} onChange={v => { setFrom(v); setLimitUsage(null); }} disabled={busy} maxLength={10} hint="YYYY-MM-DD" /><Field label="입금 종료일" value={to} onChange={v => { setTo(v); setLimitUsage(null); }} disabled={busy} maxLength={10} hint="최대 366일" />
        <Notice>결과가 0건이어도 찾기에 성공하면 1회 차감돼요.</Notice>
        <Button title="찾기" busy={busy} disabled={reading} onPress={generate} /><Button title="횟수 확인" secondary disabled={busy} onPress={() => { setLimitUsage(null); uq.retry(); }} />
      </View>
      <View style={s.gap}><Text style={s.sectionTitle}>지난 후보</Text>{rq.data ? <>{rq.data.items.length ? rq.data.items.map(item => <View key={item.id} style={s.item}><Text style={s.itemTitle}>{dateLabel(item.from)} ~ {dateLabel(item.to)}</Text><Text style={s.muted}>{time(item.createdAt)} · 입금 {item.sourceCounts.paymentCount}건 / 청구 {item.sourceCounts.invoiceCount}건</Text><Button title="열기" label={`${dateLabel(item.from)} ~ ${dateLabel(item.to)} 저장 결과 열기`} secondary disabled={busy || reading} onPress={() => openRun(item.id)} /></View>) : <Text style={s.body}>지난 후보가 없어요.</Text>}<Pager page={runPage} hasNext={rq.data.hasNext} disabled={busy || reading} previous={() => setRunPage(v => v - 1)} next={() => setRunPage(v => v + 1)} /></> : rq.error ? <QueryError text={rq.error} retry={rq.retry} /> : <Loading />}</View>
      {reading ? <Loading /> : null}
      {run ? <View style={s.gap}><Text style={s.sectionTitle}>연결 후보</Text><Notice>{time(run.createdAt)} 기준이라 지금 잔액과 다를 수 있어요.</Notice><Text style={s.body}>{presenceText[run.dataPresence] ?? '자료 상태를 확인해 주세요.'}</Text><Text style={s.muted}>입금 {run.sourceCounts.paymentCount}건 · 미수 청구 {run.sourceCounts.invoiceCount}건</Text>
        {run.payments.map(item => <View key={item.payment.id} style={[s.surface, s.gap]}><Text style={s.sectionTitle}>{paymentLabel(item.payment)}</Text><Text style={s.body}>입금 {money(item.payment.amount)} · 남은 금액 {money(item.payment.unallocatedAmount)}</Text><SourceEvidence w={w} paymentId={item.payment.id} disabled={busy} />
          {!item.candidates.length ? <Notice>후보가 없어요. 미입금이라는 뜻은 아니에요.</Notice> : item.candidates.map(candidate => {
            const invoice = run.invoices.find(i => i.id === candidate.invoiceId); if (!invoice) return <Notice key={candidate.invoiceId}>청구 정보를 찾지 못해 담을 수 없어요.</Notice>;
            return <View key={candidate.invoiceId} style={s.item}><Text style={s.itemTitle}>{invoice.counterpartyName || '거래처명 미기재'} · {invoice.invoiceNumber}</Text><Text style={s.body}>제안 {money(candidate.suggestedAmount)}</Text><Text style={s.body}>청구 {money(invoice.amount)} · 미수 {money(invoice.outstandingAmount)}</Text><Text style={s.body}>청구일 {dateLabel(invoice.issueDate)} · 기한 {dateLabel(invoice.dueDate)}</Text>{candidate.reasons.map((v, i) => <Text key={`r${i}`} style={s.muted}>근거: {evidenceText[v] ?? '추가 근거 확인 필요'}</Text>)}{candidate.warnings.map((v, i) => <Text key={`w${i}`} style={s.muted}>주의: {evidenceText[v] ?? '추가 주의사항 확인 필요'}</Text>)}<Button title="담기" label={`${paymentLabel(item.payment)} → ${invoice.invoiceNumber} 초안에 담기`} secondary disabled={busy || reading} onPress={() => append({ paymentId: item.payment.id, invoiceId: invoice.id, amount: candidate.suggestedAmount }, paymentLabel(item.payment), `${invoice.counterpartyName} · ${invoice.invoiceNumber}`)} /></View>;
          })}{item.candidatesTruncated ? <Notice>후보 {item.totalCandidateCount}건 중 일부만 보여요.</Notice> : null}</View>)}
        <Notice>이름이 같아도 같은 회사라는 보장은 없어요.</Notice></View> : null}
      <Button title={manual ? '닫기' : '직접 선택'} secondary disabled={busy || reading} onPress={() => setManual(v => !v)} />
      {manual ? <ManualPicker w={w} refresh={refresh} disabled={busy || reading} append={append} /> : null}
      <View style={[s.surface, s.gap]}><Text style={s.sectionTitle}>연결 초안 · {lines.length}행</Text><Text style={s.body}>나눠 받은 입금은 행을 나눠 담아 주세요.</Text>
        {lines.length ? lines.map((line, index) => <View key={`${line.paymentId}:${line.invoiceId}`} style={s.item}><Text style={s.itemTitle}>{labels[`p:${line.paymentId}`] || '선택한 입금'} → {labels[`i:${line.invoiceId}`] || '선택한 청구'}</Text><Field label={`${index + 1}행 연결 금액 (원)`} value={line.amount} numeric maxLength={13} disabled={busy || reading} onChange={amount => edit(lines.map((l, i) => i === index ? { ...l, amount } : l))} hint="숫자만" /><Button title={`${index + 1}행 제거`} quiet disabled={busy || reading} onPress={() => edit(lines.filter((_, i) => i !== index))} /></View>) : <Text style={s.body}>후보나 직접 선택으로 담아 주세요.</Text>}
        <Field label="연결 사유 (선택)" value={reason} maxLength={1000} multiline disabled={busy || reading} onChange={v => { readEpoch.current++; setReason(v); setReview(null); }} />
        <Button title="잔액 확인" secondary disabled={!lines.length || busy || reading} onPress={preview} />
        {review ? <><Text style={s.sectionTitle}>확정 전 확인</Text><Text style={s.muted}>{time(review.checkedAt)} 기준 잔액</Text>{review.lines.map((value, i) => <View key={i} style={s.item}><Text style={s.itemTitle}>{i + 1}행 · {labels[`p:${value.line.paymentId}`]} → {labels[`i:${value.line.invoiceId}`]}</Text><Text style={s.body}>연결할 금액 {money(value.line.amount)}</Text><Text style={s.body}>입금 남은 금액 {money(value.payment.unallocatedAmount)}</Text><Text style={s.body}>청구 미수 {money(value.invoice.outstandingAmount)}</Text></View>)}<Notice>장부상 연결일 뿐, 실제 돈은 움직이지 않아요.</Notice><Button title="연결 확정" busy={busy} onPress={confirm} /><Button title="수정하기" secondary disabled={busy} onPress={() => setReview(null)} /></> : null}
      </View>
      {result ? <View style={s.gap}><Text style={s.sectionTitle}>확정 결과</Text><AllocationDetail key={`${result}:${revision}`} w={w} id={result} refresh={refresh + revision} busyChange={mutationChange} changed={changed} cancellations={cancellations.current} /></View> : null}
    </View>
  </>;
}
function uncertain(error: unknown) { return error instanceof ApiError && (error.status === 0 || error.status >= 500); }
function time(value: string) { return new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value)); }
function paymentLabel(p: { payerName: string | null; bookedDate: string; amount?: string }) { return `${p.payerName || '입금자 미기재'} · ${dateLabel(p.bookedDate)}${p.amount ? ` · ${money(p.amount)}` : ''}`; }
function UsageView({ value }: { value: Usage }) { return <View style={s.gap}><Text style={s.body}>남은 {value.remaining}회 / {value.limit}회</Text><Text style={s.muted}>{new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', dateStyle: 'medium' }).format(new Date(value.resetAt))} 초기화</Text></View>; }
function Pager({ page, hasNext, disabled, previous, next }: { page: number; hasNext: boolean; disabled: boolean; previous(): void; next(): void }) { return <View style={s.pager}><Button title="이전" label="이전 페이지" secondary disabled={page === 0 || disabled} onPress={previous} /><Text style={s.muted}>{page + 1}페이지</Text><Button title="다음" label="다음 페이지" secondary disabled={!hasNext || disabled} onPress={next} /></View>; }
function SourceEvidence({ w, paymentId, disabled }: { w: Workspace; paymentId: string; disabled: boolean }) {
  const [opened, setOpened] = useState(false);
  return opened ? <SourceContent w={w} paymentId={paymentId} /> : <Button title="출처 보기" label="입금 원본 출처 확인" quiet disabled={disabled} onPress={() => setOpened(true)} />;
}
function SourceContent({ w, paymentId }: { w: Workspace; paymentId: string }) {
  const q = useLoad(async () => {
    const payment = await w.api.request<Payment>(`${w.prefix}/payments/${paymentId}`);
    if (payment.sourceKind === 'MANUAL') return { kind: 'MANUAL' as const };
    if (payment.sourceKind !== 'BANK_CSV') throw new Error('입금 출처 유형을 확인하지 못했어요.');
    const row = await w.api.request<{ importId: string; recordNumber: number; bankAccountKey: string; sourceLineId: string; bookedDate: string; payerName: string | null; amount: string; note: string | null; originalCells: unknown }>(`${w.prefix}/payments/${paymentId}/source`);
    const file = await w.api.request<{ filename: string }>(`${w.prefix}/bank-imports/${row.importId}`);
    return { ...row, filename: file.filename, kind: 'BANK_CSV' as const };
  }, [paymentId]);
  return q.data?.kind === 'MANUAL' ? <Notice>직접 등록한 입금이라 CSV 출처가 없어요.</Notice> : q.data ? <View style={s.gap}><Text style={s.badge}>CSV 출처</Text><Text style={s.body}>{money(q.data.amount)} · {dateLabel(q.data.bookedDate)} · {q.data.payerName || '입금자 미기재'}</Text><Text style={s.body}>파일 {q.data.filename} · 거래번호 {q.data.sourceLineId}</Text>{q.data.note ? <Text style={s.body}>{q.data.note}</Text> : null}<Text style={s.muted}>원본 셀: {Array.isArray(q.data.originalCells) ? q.data.originalCells.map(String).join(' / ') : '셀 정보 확인 필요'}</Text></View> : q.error ? <><Notice>출처를 불러오지 못했어요.</Notice><Button title="다시 시도" label="출처 다시 조회" secondary onPress={q.retry} /></> : <Loading />;
}
function ManualPicker({ w, refresh, disabled, append }: { w: Workspace; refresh: number; disabled: boolean; append(line: AllocationLine, payment: string, invoice: string): void }) {
  const [paymentPage, setPaymentPage] = useState(0), [invoicePage, setInvoicePage] = useState(0), [payment, setPayment] = useState<LedgerItem | null>(null), [invoice, setInvoice] = useState<LedgerItem | null>(null), [amount, setAmount] = useState('');
  const pq = useLoad(() => ledger(w, 'payments', paymentPage, 5), [paymentPage, refresh]);
  const iq = useLoad(() => ledger(w, 'invoices', invoicePage, 5), [invoicePage, refresh]);
  return <View style={[s.surface, s.gap]}><Text style={s.sectionTitle}>직접 선택</Text><Notice>남은 금액이 있는 입금·청구만 고를 수 있어요.</Notice><Text style={s.sectionTitle}>입금 선택</Text>{pq.data ? <>{pq.data.items.length ? pq.data.items.map(item => <View key={item.payment!.id} style={s.item}><Text style={s.body}>{paymentLabel(item.payment!)} · 남은 금액 {money(item.paymentBalance!.unallocatedAmount)}</Text><Button title={`선택${payment?.payment?.id === item.payment!.id ? '됨' : ''}`} label={`${paymentLabel(item.payment!)} 선택${payment?.payment?.id === item.payment!.id ? '됨' : ''}`} secondary disabled={disabled || item.paymentBalance!.unallocatedAmount === '0'} onPress={() => setPayment(item)} /></View>) : <Text style={s.body}>입금이 없어요.</Text>}<Pager page={paymentPage} hasNext={pq.data.hasNext} disabled={disabled} previous={() => setPaymentPage(v => v - 1)} next={() => setPaymentPage(v => v + 1)} /></> : pq.error ? <QueryError text={pq.error} retry={pq.retry} /> : <Loading />}
    <Text style={s.sectionTitle}>청구 선택</Text>{iq.data ? <>{iq.data.items.length ? iq.data.items.map(item => <View key={item.invoice!.id} style={s.item}><Text style={s.body}>{item.customer!.name} · {item.invoice!.invoiceNumber} · 미수 {money(item.invoiceBalance!.outstandingAmount)}</Text><Button title={`선택${invoice?.invoice?.id === item.invoice!.id ? '됨' : ''}`} label={`${item.invoice!.invoiceNumber} 선택${invoice?.invoice?.id === item.invoice!.id ? '됨' : ''}`} secondary disabled={disabled || item.invoiceBalance!.outstandingAmount === '0'} onPress={() => setInvoice(item)} /></View>) : <Text style={s.body}>청구가 없어요.</Text>}<Pager page={invoicePage} hasNext={iq.data.hasNext} disabled={disabled} previous={() => setInvoicePage(v => v - 1)} next={() => setInvoicePage(v => v + 1)} /></> : iq.error ? <QueryError text={iq.error} retry={iq.retry} /> : <Loading />}
    {payment ? <Text style={s.badge}>선택 입금: {paymentLabel(payment.payment!)}</Text> : null}{invoice ? <Text style={s.badge}>선택 청구: {invoice.customer!.name} · {invoice.invoice!.invoiceNumber}</Text> : null}<Field label="연결 금액 (원)" numeric value={amount} disabled={disabled} maxLength={13} onChange={setAmount} hint="숫자만" /><Button title="담기" label="직접 선택한 행 초안에 담기" secondary disabled={disabled || !payment || !invoice || !validAmount(amount)} onPress={() => { if (payment && invoice) append({ paymentId: payment.payment!.id, invoiceId: invoice.invoice!.id, amount }, paymentLabel(payment.payment!), `${invoice.customer!.name} · ${invoice.invoice!.invoiceNumber}`); }} />
  </View>;
}
function History({ w, refresh, busyChange, changed, cancellations }: Props & { cancellations: CancelMemory }) {
  const [page, setPage] = useState(0), [id, setId] = useState<string | null>(null), [busy, setBusy] = useState(false);
  const q = useLoad(() => w.api.request<Page<Allocation>>(`${w.prefix}/allocations?page=${page}&size=5`), [page, refresh]);
  return <View style={s.gap}><Text style={s.sectionTitle}>최근 연결 이력</Text><Button title="새로고침" label="이력 새로고침" secondary disabled={busy} onPress={q.retry} />{q.data ? <>{q.data.items.length ? q.data.items.map((item, index) => <View key={item.id} style={s.item}><Text style={s.itemTitle}>{item.status === 'CANCELLED' ? '취소됨' : '확정됨'} · {time(item.createdAt)}</Text><Text style={s.body}>{item.lines.length}행 · {item.reason || '사유 없음'}</Text><Button title="상세" label={`${index + 1}번 연결 이력 상세`} secondary disabled={busy} onPress={() => setId(item.id)} /></View>) : <Empty title="연결 이력이 없어요" text="확정하거나 취소한 연결이 여기 남아요." />}<Pager page={page} hasNext={q.data.hasNext} disabled={busy} previous={() => setPage(v => v - 1)} next={() => setPage(v => v + 1)} /></> : q.error ? <QueryError text={q.error} retry={q.retry} /> : <Loading />}{id ? <AllocationDetail key={id} w={w} id={id} refresh={refresh} busyChange={value => { setBusy(value); busyChange(value); }} changed={changed} cancellations={cancellations} /> : null}</View>;
}
function HistoryLine({ w, line }: { w: Workspace; line: AllocationLine }) {
  const q = useLoad(async () => {
    const [invoice, payment] = await Promise.all([invoiceDetail(w, line.invoiceId), w.api.request<Payment>(`${w.prefix}/payments/${line.paymentId}`)]);
    return `${paymentLabel(payment)} → ${invoice.customer.name} · ${invoice.invoice.invoiceNumber}`;
  }, [line.paymentId, line.invoiceId]);
  return <View style={s.gap}><Text style={s.body}>{money(line.amount)}</Text>{q.data ? <Text style={s.muted}>{q.data}</Text> : q.error ? <QueryError text="입금·청구 이름을 불러오지 못했어요." retry={q.retry} /> : <Text style={s.muted}>불러오는 중이에요.</Text>}</View>;
}
function AllocationDetail({ w, id, refresh, busyChange, changed, cancellations }: { w: Workspace; id: string; refresh: number; busyChange(value: boolean): void; changed(): void; cancellations: CancelMemory }) {
  if (!cancellations[id]) cancellations[id] = { command: createCommand(), reason: '' };
  const memory = cancellations[id];
  const [reason, setReason] = useState(memory.reason), [stage, setStage] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState(''), [notice, setNotice] = useState(''), [revision, setRevision] = useState(0);
  const command = memory.command, locked = useRef(false);
  const [visibleLines, setVisibleLines] = useState(10);
  const q = useLoad(() => w.api.request<Allocation>(`${w.prefix}/allocations/${id}`), [id, refresh, revision]);
  async function cancel() {
    if (!stage || locked.current || !reason.trim() || Array.from(reason.trim()).length > 1000) return;
    const body = { reason: reason.trim() }; locked.current = true; setBusy(true); busyChange(true); setError('');
    try {
      await w.api.request<Allocation>(`${w.prefix}/allocations/${id}/cancel`, { method: 'POST', body, key: command.forPayload({ id, ...body }) });
      command.succeeded(); memory.reason = ''; setStage(false); setReason(''); setNotice('연결을 취소했어요.'); setRevision(v => v + 1); changed();
    } catch (e) { if (!(e instanceof StaleSession)) setError(`${failText(e)}${uncertain(e) ? ' 이미 취소됐을 수도 있어요. 사유를 바꾸지 말고 다시 눌러 주세요.' : ' 새로고침해 주세요.'}`); }
    finally { locked.current = false; setBusy(false); busyChange(false); }
  }
  return <View style={[s.surface, s.gap]}><Text style={s.sectionTitle}>연결 상세</Text>{notice ? <Notice>{notice}</Notice> : null}{error ? <Notice error>{error}</Notice> : null}<Button title="새로고침" label="연결 상태 새로고침" secondary disabled={busy} onPress={q.retry} />{q.data ? <><Text style={s.badge}>{q.data.status === 'CANCELLED' ? '취소됨' : '확정됨'}</Text><Text style={s.body}>확정 {time(q.data.createdAt)} · 사유 {q.data.reason || '없음'}</Text>{q.data.lines.slice(0, visibleLines).map((line, i) => <HistoryLine key={i} w={w} line={line} />)}{visibleLines < q.data.lines.length ? <Button title="더 보기" label="연결 행 더 보기" secondary disabled={busy} onPress={() => setVisibleLines(v => v + 10)} /> : null}<Text style={s.sectionTitle}>변경 이력</Text>{q.data.audit.map((a, i) => <Text key={i} style={s.body}>{a.eventType === 'CANCELLED' || a.eventType === 'CANCEL' ? '취소' : '확정'} · {time(a.createdAt)} · {a.reason || '사유 없음'}</Text>)}{q.data.cancellation ? <Notice>취소 {time(q.data.cancellation.createdAt)} · 사유 {q.data.cancellation.reason}</Notice> : <><Field label="취소 사유 (필수)" value={reason} multiline maxLength={1000} disabled={busy} onChange={v => { memory.reason = v; setReason(v); setStage(false); }} />{stage ? <><Notice>이 연결 전체를 취소해요. 환불이나 실제 돈 이동은 없어요.</Notice><Button title="취소 확정" onPress={cancel} busy={busy} /><Button title="돌아가기" label="취소하지 않고 돌아가기" secondary disabled={busy} onPress={() => setStage(false)} /></> : <Button title="연결 취소" secondary disabled={busy || !reason.trim()} onPress={() => setStage(true)} />}</>}</> : q.error ? <QueryError text={q.error} retry={q.retry} /> : <Loading />}</View>;
}
