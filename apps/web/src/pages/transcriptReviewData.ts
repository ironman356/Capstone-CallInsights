// Fictional transcripts and direct approach comparisons for the local preview.
export type ReviewTone = "good" | "warning" | "info";
export interface ReviewTurn {
  speaker: "Agent" | "Customer";
  time: string;
  text: string;
  highlight?: string;
  note?: string;
  tone?: ReviewTone;
}
export interface ReviewApproach {
  label: string;
  calls: number;
  resolved: number;
  repeat7d: number;
  transferred: number;
  averageHandleSeconds: number;
  handleStdDevSeconds: number;
  medianHandleSeconds: number;
  p90HandleSeconds: number;
}
export interface ReviewBehavior {
  id: string;
  rating: "good" | "bad";
  turn: number;
  title: string;
  detail: string;
  evidence: number[];
  analysis: { issue: string; taken: ReviewApproach; better: ReviewApproach };
}
export interface ReviewCall {
  id: string;
  title: string;
  duration: string;
  comparisonScope: string;
  defaultBehavior: string;
  turns: ReviewTurn[];
  behaviors: ReviewBehavior[];
}

// Group sizes, outcomes, and duration summaries are mocked. Rates and changes are derived from these values.
export const reviewCalls: ReviewCall[] = [
  {
    id: "DEMO-0248", title: "Escrow payment increase", duration: "08:56",
    comparisonScope: "Escrow payment-change calls", defaultBehavior: "payment-clarity",
    turns: [
      {"speaker":"Agent","time":"00:00","text":"Thank you for calling SPS. This call may be recorded. We’ve completed verification. How can I help today?"},
      {"speaker":"Customer","time":"00:14","text":"I got a letter saying my payment is going up by $180. I’ve never missed a payment. Why am I being charged more?","highlight":"I’ve never missed a payment.","tone":"info"},
      {"speaker":"Agent","time":"00:32","text":"I can see why that would be frustrating, especially when you’ve paid on time. Let’s go through the escrow letter together.","highlight":"I can see why that would be frustrating","note":"Acknowledged the customer’s concern","tone":"good"},
      {"speaker":"Customer","time":"00:51","text":"Right. It says ‘shortage.’ Is that a late fee? I don’t understand what I did wrong.","highlight":"Is that a late fee?","tone":"warning"},
      {"speaker":"Agent","time":"01:28","text":"Your property taxes increased, so there’s a shortage in your escrow account. You can pay the shortage in full or spread it over 12 months.","highlight":"pay the shortage in full or spread it over 12 months","note":"Options given; total monthly payment still unclear","tone":"warning"},
      {"speaker":"Customer","time":"01:56","text":"So if I pay that shortage now, my payment goes back to what it was?","highlight":"my payment goes back to what it was?","tone":"warning"},
      {"speaker":"Agent","time":"02:13","text":"The shortage portion would be removed. Your ongoing escrow payment also changed because of the new tax amount. Let me look at that breakdown."},
      {"speaker":"Customer","time":"02:42","text":"That’s what I’m trying to figure out. I need to know exactly how much to set aside every month."},
      {"speaker":"Agent","time":"03:08","text":"I’ll request a written breakdown of the new payment and both options. It should be available in your portal in two business days.","note":"Next step and delivery timeline provided","tone":"good"},
      {"speaker":"Customer","time":"03:42","text":"Okay, but I still don’t know which amount to pay next month. I’ll check the breakdown and call back if I need to."},
      {"speaker":"Agent","time":"04:12","text":"I’ve noted your question about next month’s payment on the request. Is there anything else I can help you with?"},
      {"speaker":"Customer","time":"04:29","text":"Yes, one more thing. My autopay is still set for the old amount. Will that change too?"},
      {"speaker":"Agent","time":"04:43","text":"Your autopay arrangement is still active. Let me check the amount on the next scheduled payment."},
      {"speaker":"Customer","time":"05:02","text":"I don’t want the wrong amount coming out and then another letter saying I haven’t paid enough."},
      {"speaker":"Agent","time":"05:20","text":"I need an escrow specialist to confirm that breakdown. May I place you on a brief hold while I check whether someone is available?"},
      {"speaker":"Customer","time":"05:30","text":"Okay, as long as I don’t have to explain all of this again."},
      {"speaker":"Agent","time":"06:25","text":"Thank you for waiting. The specialist isn’t available right now. I can request a callback from the escrow team."},
      {"speaker":"Customer","time":"06:44","text":"Who will call me, and when? My payment is due next week."},
      {"speaker":"Agent","time":"07:01","text":"The escrow team will review the request. I don’t have a confirmed callback time to give you."},
      {"speaker":"Customer","time":"07:25","text":"Please put both things in there: what I actually owe next month and whether autopay is going to take the right amount."},
      {"speaker":"Agent","time":"07:40","text":"I’ve added both questions to the request. The written breakdown should still be in your portal within two business days."},
      {"speaker":"Customer","time":"08:01","text":"All right. I’m still not sure how much to leave in the account, but I’ll look for that."},
      {"speaker":"Agent","time":"08:12","text":"To recap, check the portal in two business days. If the breakdown isn’t there, call us and refer to this request."},
      {"speaker":"Customer","time":"08:28","text":"Yes. I just need to speak with someone before that payment comes out."},
      {"speaker":"Agent","time":"08:40","text":"I’ll leave the request open for the escrow team. Thank you for calling SPS."},
      {"speaker":"Customer","time":"08:49","text":"Okay. Thank you."},
    ],
    behaviors: [
      {
        id: "empathy", rating: "good", turn: 2,
        title: "Acknowledged the payment history",
        detail: "Recognizes that the customer has paid on time before explaining the increase.", evidence: [2],
        analysis: {
          issue: "Concern about a payment increase despite paying on time.",
          taken: {"label":"Acknowledge the customer’s payment history.","calls":260,"resolved":179,"repeat7d":65,"transferred":39,"averageHandleSeconds":426,"handleStdDevSeconds":142,"medianHandleSeconds":398,"p90HandleSeconds":631},
          better: {"label":"Pair acknowledgment with a plan to explain the payment change.","calls":160,"resolved":130,"repeat7d":19,"transferred":15,"averageHandleSeconds":444,"handleStdDevSeconds":98,"medianHandleSeconds":429,"p90HandleSeconds":574},
        },
      },
      {
        id: "payment-clarity", rating: "bad", turn: 4,
        title: "Left the monthly amount unclear",
        detail: "The customer still thinks paying off the shortage will restore the old payment.", evidence: [4,5],
        analysis: {
          issue: "Unclear monthly payment after an escrow increase.",
          taken: {"label":"Explain shortage repayment options.","calls":186,"resolved":82,"repeat7d":63,"transferred":37,"averageHandleSeconds":512,"handleStdDevSeconds":164,"medianHandleSeconds":474,"p90HandleSeconds":733},
          better: {"label":"Compare total monthly payments under both repayment options.","calls":234,"resolved":159,"repeat7d":44,"transferred":26,"averageHandleSeconds":418,"handleStdDevSeconds":108,"medianHandleSeconds":401,"p90HandleSeconds":562},
        },
      },
      {
        id: "delivery-window", rating: "good", turn: 8,
        title: "Set a delivery window",
        detail: "Says where the written breakdown will appear and gives a two-business-day window.", evidence: [8],
        analysis: {
          issue: "Payment details are deferred to a written breakdown.",
          taken: {"label":"Provide a document delivery window.","calls":240,"resolved":170,"repeat7d":54,"transferred":32,"averageHandleSeconds":425,"handleStdDevSeconds":137,"medianHandleSeconds":399,"p90HandleSeconds":627},
          better: {"label":"Confirm the payment amount now and provide written confirmation.","calls":180,"resolved":145,"repeat7d":23,"transferred":17,"averageHandleSeconds":438,"handleStdDevSeconds":102,"medianHandleSeconds":423,"p90HandleSeconds":575},
        },
      },
      {
        id: "hold-permission", rating: "good", turn: 14,
        title: "Asked before placing on hold",
        detail: "Explains why a specialist is needed and gets the customer’s agreement.", evidence: [14,15],
        analysis: {
          issue: "A specialist is needed to confirm the payment breakdown.",
          taken: {"label":"Explain the hold and ask permission.","calls":250,"resolved":179,"repeat7d":55,"transferred":37,"averageHandleSeconds":512,"handleStdDevSeconds":172,"medianHandleSeconds":476,"p90HandleSeconds":779},
          better: {"label":"Set hold expectations and prepare the specialist with the open questions.","calls":170,"resolved":139,"repeat7d":24,"transferred":18,"averageHandleSeconds":493,"handleStdDevSeconds":128,"medianHandleSeconds":465,"p90HandleSeconds":658},
        },
      },
      {
        id: "callback-window", rating: "bad", turn: 18,
        title: "No callback time confirmed",
        detail: "The payment is due next week, but the customer gets no callback deadline.", evidence: [16,17,18],
        analysis: {
          issue: "A callback is needed before the next payment is due.",
          taken: {"label":"Request a callback without a confirmed deadline.","calls":213,"resolved":77,"repeat7d":91,"transferred":67,"averageHandleSeconds":536,"handleStdDevSeconds":188,"medianHandleSeconds":487,"p90HandleSeconds":799},
          better: {"label":"Confirm callback ownership, a response window, and a fallback.","calls":207,"resolved":155,"repeat7d":33,"transferred":27,"averageHandleSeconds":428,"handleStdDevSeconds":114,"medianHandleSeconds":410,"p90HandleSeconds":580},
        },
      },
      {
        id: "documented-request", rating: "good", turn: 20,
        title: "Recorded both questions",
        detail: "Adds the monthly total and the scheduled autopay amount to the same request.", evidence: [19,20],
        analysis: {
          issue: "Both the monthly total and autopay amount remain open.",
          taken: {"label":"Record both questions in a follow-up request.","calls":235,"resolved":174,"repeat7d":47,"transferred":28,"averageHandleSeconds":439,"handleStdDevSeconds":145,"medianHandleSeconds":411,"p90HandleSeconds":669},
          better: {"label":"Assign an owner and response date to each unresolved question.","calls":185,"resolved":154,"repeat7d":24,"transferred":16,"averageHandleSeconds":451,"handleStdDevSeconds":110,"medianHandleSeconds":432,"p90HandleSeconds":599},
        },
      },
      {
        id: "unresolved-close", rating: "bad", turn: 24,
        title: "Closed without an amount to pay",
        detail: "The customer still cannot budget for the payment. The request stays open.", evidence: [22,23,24],
        analysis: {
          issue: "The customer still cannot determine the amount to pay.",
          taken: {"label":"Close the call with an open team request.","calls":264,"resolved":105,"repeat7d":137,"transferred":84,"averageHandleSeconds":502,"handleStdDevSeconds":177,"medianHandleSeconds":458,"p90HandleSeconds":765},
          better: {"label":"Verify the monthly total and scheduled autopay before closing.","calls":156,"resolved":122,"repeat7d":23,"transferred":14,"averageHandleSeconds":465,"handleStdDevSeconds":123,"medianHandleSeconds":439,"p90HandleSeconds":625},
        },
      },
    ],
  },
  {
    id: "DEMO-0193", title: "Autopay and a disputed late fee", duration: "03:24",
    comparisonScope: "Autopay and disputed-fee calls", defaultBehavior: "vague-callback",
    turns: [
      {"speaker":"Agent","time":"00:00","text":"Thank you for calling SPS. This call may be recorded. Verification is complete. What can I help with today?"},
      {"speaker":"Customer","time":"00:16","text":"Autopay was supposed to come out automatically. Now there’s a late fee, and this is the second time I’ve called.","highlight":"the second time I’ve called","tone":"warning"},
      {"speaker":"Agent","time":"00:34","text":"I understand why you’re upset about having to call again. I’ll check both the payment and the fee.","note":"Recognized repeat-call frustration","tone":"good"},
      {"speaker":"Customer","time":"00:55","text":"I need someone to fix it. I can’t keep checking whether the payment actually went through."},
      {"speaker":"Agent","time":"01:18","text":"The payment has posted now. I’ll send the fee to another team for review. They’ll get back to you.","highlight":"They’ll get back to you.","note":"Escalation has no owner or response deadline","tone":"warning"},
      {"speaker":"Customer","time":"01:42","text":"Who is going to call me, and when? That’s what I was told last time."},
      {"speaker":"Agent","time":"02:06","text":"The fee review team handles these requests. I don’t have a confirmed response date to give you."},
      {"speaker":"Customer","time":"02:33","text":"Then I’d like a supervisor. I need to know this won’t happen again next month."},
      {"speaker":"Agent","time":"02:56","text":"I’ll transfer you to a supervisor and include the details so you don’t have to start over."},
      {"speaker":"Customer","time":"03:17","text":"Okay. Please make sure they know I already called about this."},
    ],
    behaviors: [
      {
        id: "repeat-contact", rating: "good", turn: 2,
        title: "Acknowledged the second call",
        detail: "Recognizes the effort of having to call again.", evidence: [1,2],
        analysis: {
          issue: "The customer has already called about the same failed autopay.",
          taken: {"label":"Acknowledge the repeat contact.","calls":230,"resolved":145,"repeat7d":69,"transferred":46,"averageHandleSeconds":418,"handleStdDevSeconds":148,"medianHandleSeconds":388,"p90HandleSeconds":644},
          better: {"label":"Review the previous attempt and identify what remains unresolved.","calls":270,"resolved":211,"repeat7d":43,"transferred":35,"averageHandleSeconds":444,"handleStdDevSeconds":109,"medianHandleSeconds":425,"p90HandleSeconds":583},
        },
      },
      {
        id: "vague-callback", rating: "bad", turn: 4,
        title: "Promised an unspecified callback",
        detail: "‘They’ll get back to you’ leaves the customer asking who and when.", evidence: [4,5],
        analysis: {
          issue: "A disputed fee needs review after a repeat contact.",
          taken: {"label":"Route the fee review to another team.","calls":167,"resolved":63,"repeat7d":71,"transferred":48,"averageHandleSeconds":492,"handleStdDevSeconds":181,"medianHandleSeconds":445,"p90HandleSeconds":771},
          better: {"label":"Confirm the review owner, response deadline, and contact method.","calls":333,"resolved":239,"repeat7d":62,"transferred":42,"averageHandleSeconds":417,"handleStdDevSeconds":110,"medianHandleSeconds":399,"p90HandleSeconds":557},
        },
      },
      {
        id: "no-deadline", rating: "bad", turn: 6,
        title: "Left the fee review open-ended",
        detail: "Names the review team but gives no response date after the customer asks again.", evidence: [5,6],
        analysis: {
          issue: "The customer cannot tell when the fee review will finish.",
          taken: {"label":"Name the review team without a response date.","calls":212,"resolved":87,"repeat7d":85,"transferred":65,"averageHandleSeconds":506,"handleStdDevSeconds":174,"medianHandleSeconds":467,"p90HandleSeconds":771},
          better: {"label":"Confirm the review timeline and a clear follow-up point.","calls":288,"resolved":211,"repeat7d":52,"transferred":39,"averageHandleSeconds":433,"handleStdDevSeconds":118,"medianHandleSeconds":412,"p90HandleSeconds":587},
        },
      },
      {
        id: "handoff-context", rating: "good", turn: 8,
        title: "Passed context to the supervisor",
        detail: "Says the details will be included so the customer won’t have to start over.", evidence: [8],
        analysis: {
          issue: "A supervisor needs the history of an unresolved fee dispute.",
          taken: {"label":"Include case details in the handoff.","calls":285,"resolved":211,"repeat7d":40,"transferred":123,"averageHandleSeconds":455,"handleStdDevSeconds":153,"medianHandleSeconds":423,"p90HandleSeconds":694},
          better: {"label":"Confirm ownership and carry forward the prior attempts and open questions.","calls":215,"resolved":174,"repeat7d":23,"transferred":74,"averageHandleSeconds":468,"handleStdDevSeconds":125,"medianHandleSeconds":446,"p90HandleSeconds":631},
        },
      },
    ],
  },
  {
    id: "DEMO-0306", title: "Payment still showing as pending", duration: "02:48",
    comparisonScope: "Payment-posting and portal-delay calls", defaultBehavior: "posting-window",
    turns: [
      {"speaker":"Agent","time":"00:00","text":"Thank you for calling SPS. This call may be recorded. We’ve completed verification. How can I help?"},
      {"speaker":"Customer","time":"00:15","text":"My payment still shows pending, but the money has left my bank. Am I going to get a late fee?","highlight":"Am I going to get a late fee?","tone":"info"},
      {"speaker":"Agent","time":"00:33","text":"I understand why that’s worrying. Let’s check the effective date and the posting status together.","note":"Acknowledged the concern before investigating","tone":"good"},
      {"speaker":"Customer","time":"00:53","text":"I submitted it yesterday morning. I just don’t want to make the payment twice."},
      {"speaker":"Agent","time":"01:12","text":"The payment is recorded with yesterday’s effective date. The portal status can take two business days to update. You don’t need to submit a second payment.","highlight":"You don’t need to submit a second payment.","note":"Answered both the timeline and duplicate-payment concern","tone":"good"},
      {"speaker":"Customer","time":"01:39","text":"Okay, so it’s already recorded and I should check the portal tomorrow?"},
      {"speaker":"Agent","time":"01:53","text":"Yes. And if the status hasn’t updated by then, contact us with this call reference so we can check it again."},
      {"speaker":"Customer","time":"02:16","text":"That makes sense. I’ll check tomorrow instead of sending it again. Thank you."},
      {"speaker":"Agent","time":"02:33","text":"You’re welcome. Is there anything else I can help with today?"},
      {"speaker":"Customer","time":"02:42","text":"No, that answers it."},
    ],
    behaviors: [
      {
        id: "empathy", rating: "good", turn: 2,
        title: "Acknowledged the worry",
        detail: "Recognizes the concern before checking the account.", evidence: [2],
        analysis: {
          issue: "A pending portal status raises concern about a payment already sent.",
          taken: {"label":"Acknowledge the customer’s concern.","calls":320,"resolved":230,"repeat7d":70,"transferred":38,"averageHandleSeconds":326,"handleStdDevSeconds":116,"medianHandleSeconds":301,"p90HandleSeconds":502},
          better: {"label":"Pair acknowledgment with checks of receipt, posting status, and fee exposure.","calls":260,"resolved":218,"repeat7d":31,"transferred":20,"averageHandleSeconds":348,"handleStdDevSeconds":84,"medianHandleSeconds":335,"p90HandleSeconds":458},
        },
      },
      {
        id: "posting-window", rating: "good", turn: 4,
        title: "Gave a two-day posting window",
        detail: "Replaces an open-ended wait with a specific portal update window.", evidence: [4],
        analysis: {
          issue: "The portal shows a pending payment after the funds have left the bank.",
          taken: {"label":"Explain the portal update window.","calls":352,"resolved":278,"repeat7d":41,"transferred":17,"averageHandleSeconds":334,"handleStdDevSeconds":108,"medianHandleSeconds":315,"p90HandleSeconds":486},
          better: {"label":"Confirm the effective date, fee status, and next checkpoint together.","calls":228,"resolved":193,"repeat7d":18,"transferred":10,"averageHandleSeconds":351,"handleStdDevSeconds":87,"medianHandleSeconds":338,"p90HandleSeconds":464},
        },
      },
      {
        id: "fee-answer", rating: "bad", turn: 6,
        title: "Left the late-fee question open",
        detail: "Gives a portal follow-up step without answering the customer’s original fee question.", evidence: [1,6],
        analysis: {
          issue: "The original late-fee question remains unanswered.",
          taken: {"label":"Give a portal follow-up step.","calls":226,"resolved":93,"repeat7d":91,"transferred":55,"averageHandleSeconds":446,"handleStdDevSeconds":159,"medianHandleSeconds":406,"p90HandleSeconds":693},
          better: {"label":"Resolve the fee question alongside the payment-posting explanation.","calls":354,"resolved":270,"repeat7d":46,"transferred":28,"averageHandleSeconds":394,"handleStdDevSeconds":102,"medianHandleSeconds":377,"p90HandleSeconds":523},
        },
      },
      {
        id: "resolved-close", rating: "good", turn: 8,
        title: "Checked for remaining questions",
        detail: "Asks whether anything else is needed, and the customer says the question is answered.", evidence: [7,8,9],
        analysis: {
          issue: "The customer needs a clear plan while the portal updates.",
          taken: {"label":"Check for additional questions before closing.","calls":374,"resolved":290,"repeat7d":52,"transferred":26,"averageHandleSeconds":329,"handleStdDevSeconds":112,"medianHandleSeconds":306,"p90HandleSeconds":491},
          better: {"label":"Confirm the payment status, next checkpoint, and escalation path in a recap.","calls":206,"resolved":177,"repeat7d":19,"transferred":11,"averageHandleSeconds":347,"handleStdDevSeconds":85,"medianHandleSeconds":334,"p90HandleSeconds":458},
        },
      },
    ],
  },
];
