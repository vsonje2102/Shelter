"""Words of the pages for managers and accounts, and of the settings. See words.py."""

TEXTS = {
    # lists
    "of_waiting": ("Waiting for you", "तुमच्या उत्तराची वाट"), "of_nothing": ("Nothing is waiting.", "काहीही बाकी नाही."),
    "of_others": ("Other trips of your people", "तुमच्या टीमचे इतर प्रवास"), "of_no_trips": ("No trips yet.", "अजून प्रवास नाहीत."),
    "of_done_trips": ("Finished trips", "पूर्ण झालेले प्रवास"), "of_open_trip": ("Open the trip", "प्रवास उघडा"),
    "of_search": ("Name, city or trip number", "नाव, शहर किंवा प्रवास नंबर"), "of_find": ("Find", "शोधा"), "of_found": ("Found for “{text}”", "“{text}” साठी सापडले"),
    "of_none_found": ("No trip found. Try a shorter word.", "प्रवास सापडला नाही. छोटा शब्द लिहून पाहा."),
    "of_many": ("There are more. Write more letters to find fewer.", "आणखी प्रवास आहेत. जास्त अक्षरे लिहिली तर नेमके सापडतील."), "of_all_again": ("Show all lists again", "सर्व याद्या पुन्हा दाखवा"),
    "of_who": ("Who", "कोण"), "of_advance": ("Advance", "अ‍ॅडव्हान्स"), "of_state": ("State", "स्थिती"), "of_own": ("Your own trip", "तुमचा स्वतःचा प्रवास"),
    "of_list_pay": ("To pay", "पैसे द्यायचे"), "of_list_check": ("To check", "तपासायचे"), "of_list_settle": ("Money to settle", "हिशोब बाकी"),
    "of_list_out": ("On trip", "प्रवास सुरू"), "of_list_team": ("Waiting for the team", "टीमच्या उत्तराची वाट"), "of_list_asked": ("Waiting for manager", "मॅनेजरच्या उत्तराची वाट"),
    "of_list_stuck": ("Nobody can answer", "उत्तर देणारे कोणी नाही"),
    "of_stuck": ("Nobody can answer this. The person has no manager with a login, and nobody else has the right to answer. Ask the appraisal office to set the manager and "
                 "a login on the staff list, or ask the site office to give somebody the travel access “Management”.",
                 "याचे उत्तर कोणीही देऊ शकत नाही. या व्यक्तीच्या मॅनेजरचे लॉगिन नाही आणि उत्तर देण्याचा अधिकार इतर कोणाकडे नाही. स्टाफ यादीत मॅनेजर आणि लॉगिन जोडायला "
                 "अप्रेझल ऑफिसला सांगा, किंवा कोणाला तरी प्रवासासाठी “Management” अधिकार द्यायला साइट ऑफिसला सांगा."),
    "of_list_mails": ("Mails that did not go", "न गेलेले मेल"),
    "of_mails_words": ("Everybody sees the same under Travel. Tell them yourself if it cannot wait.", "हे सर्वांना “प्रवास” मध्ये दिसते. घाई असल्यास त्यांना तुम्ही स्वतः सांगा."),
    "of_mail_says": ("What the mail says", "मेलमध्ये काय आहे"), "of_mail_why": ("What happened", "काय झाले"), "of_mail_tries": ("Tried", "किती वेळा पाठवला"),
    "of_mail_to_nobody": ("Nobody has got it yet.", "अजून कोणालाही मिळाला नाही."), "of_mail_not_to": ("It did not reach {names}.", "हा मेल यांना मिळाला नाही: {names}."),
    "of_mail_refused": ("The mail id was refused. Ask the data team to correct it.", "मेल आयडी चालत नाही. तो दुरुस्त करायला डेटा टीमला सांगा."),
    "of_mail_by_itself": ("The system tries again by itself.", "सिस्टीम आपोआप पुन्हा पाठवेल."), "of_mail_given_up": ("The system does not try any more.", "सिस्टीम आता पुन्हा पाठवणार नाही."),
    "of_mail_again": ("Try again", "पुन्हा पाठवा"), "of_mail_again_done": ("It is being sent again. Look here again in a few minutes.", "मेल पुन्हा पाठवत आहोत. काही मिनिटांनी इथे पुन्हा पाहा."),
    "of_mail_again_gone": ("This mail has gone, or is being sent right now.", "हा मेल गेला आहे किंवा आत्ताच पाठवला जात आहे."),
    "of_no_mail_1": ("1 person has no mail id.", "1 व्यक्तीचा मेल आयडी नाही."), "of_no_mail_n": ("{n} people have no mail id.", "{n} जणांचा मेल आयडी नाही."),
    "of_no_mail_boss": ("The manager has no mail id", "मॅनेजरचा मेल आयडी नाही"), "of_no_mail_tell": ("Tell them yourself. They see it only here under Travel.", "त्यांना स्वतः सांगा. त्यांना हे फक्त “प्रवास” मध्ये दिसते."),
    "of_approved": ("Approved", "मंजूर रक्कम"), "of_to_pay": ("Still to pay", "अजून द्यायचे"), "of_spent": ("Spent", "झालेला खर्च"), "of_left": ("Not checked", "तपासायचे बाकी"),
    "of_to_take": ("Team gives back", "टीमकडून परत घ्यायचे"), "of_to_give": ("Shelter pays", "शेल्टरने द्यायचे"), "of_even": ("Nothing to give or take", "देणे-घेणे नाही"),
    "of_open_for": ("Advance open for", "अ‍ॅडव्हान्स किती दिवस बाकी"), "of_due": ("Expenses due by", "खर्च पाठवण्याची शेवटची तारीख"), "of_late": ("Late", "उशीर झाला"),
    "of_team_words": ("Sent back for a change. The team has to send it again.", "बदलासाठी परत पाठवले. टीमने पुन्हा पाठवायचे आहे."),
    "of_what_back": ("What is with the team", "टीमकडे काय आहे"), "of_back_change": ("The request", "विनंती"), "of_back_fix": ("The expenses", "खर्च"), "of_since_head": ("Since", "कधीपासून"),
    "of_first": ("The manager answers first. After that accounts can pay, ask for a change or reject.",
                 "आधी मॅनेजर उत्तर देतील. त्यानंतर अकाउंट्स पैसे देऊ शकते, बदल सांगू शकते किंवा नामंजूर करू शकते."),
    "of_asked_for": ("Asked for", "काय मागितले"), "of_can_answer": ("Can answer", "उत्तर देऊ शकतात"), "of_asked_on": ("Asked on", "कधी मागितले"), "of_closes_on": ("Closes on", "कधी बंद होईल"),
    "of_state_asked": ("Waiting for manager", "मॅनेजरच्या उत्तराची वाट"), "of_state_change": ("Request is back with the team", "विनंती टीमकडे परत"),
    "of_state_rejected": ("Not approved", "नामंजूर"), "of_state_lapsed": ("Closed without an answer", "उत्तर न मिळाल्याने बंद"), "of_state_withdrawn": ("Taken back by the team", "टीमने मागे घेतले"),
    "of_state_approved": ("Approved, to be paid", "मंजूर, पैसे द्यायचे"), "of_state_open": ("On trip", "प्रवास सुरू"), "of_state_sent": ("Accounts is checking", "अकाउंट्स तपासत आहे"),
    "of_state_fix": ("Expenses are back with the team", "खर्च टीमकडे परत"), "of_state_settle": ("Money to settle", "हिशोब बाकी"), "of_state_closed": ("Finished", "पूर्ण झाले"),
    "of_state_ended": ("Approval taken back", "मंजुरी मागे घेतली"),
    # the manager's answer
    "of_your_answer": ("Your answer", "तुमचे उत्तर"), "of_asks": ("{name} asks for {amount}", "{name} यांना {amount} हवे आहेत"),
    "of_asks_days": ("{name} needs {days} more ({span})", "{name} यांना {days} जास्त हवे आहेत ({span})"),
    "of_asks_person": ("{name} asks: may {person} join the trip?", "{name} विचारतात: {person} यांनीही प्रवासात यावे का?"),
    "of_more_days": ("More days", "जास्त दिवस"), "of_one_more": ("One more person", "आणखी एक व्यक्ती"),
    "of_extra_da": ("Daily money (DA) for this", "यासाठी रोजचा भत्ता (DA)"), "of_extra_no_advance": ("No new advance. The costs are settled after the trip.", "नवीन अ‍ॅडव्हान्स नाही. खर्चाचा हिशोब प्रवासानंतर होईल."),
    "of_line_da": ("Daily money (DA)", "रोजचा भत्ता (DA)"), "of_line_fare": ("Going and coming back", "जाणे आणि येणे"), "of_line_hotel": ("Hotel, like earlier trips", "हॉटेल, आधीच्या प्रवासांप्रमाणे"),
    "of_line_local": ("Auto and bus in the city", "शहरातील रिक्षा आणि बस"), "of_no_rate": ("no rate yet", "अजून दर नाही"), "of_counted": ("Counted from the rates", "दरांवरून केलेला हिशोब"),
    "of_more_than": ("{amount} more than counted.", "हिशोबापेक्षा {amount} जास्त."), "of_less_than": ("{amount} less than counted.", "हिशोबापेक्षा {amount} कमी."),
    "of_old": ("An older advance is not settled: {amount}, {city}, {day} ({number}).", "जुन्या अ‍ॅडव्हान्सचा हिशोब बाकी आहे: {amount}, {city}, {day} ({number})."),
    "of_elsewhere": ("{name} is already on another trip on some of these days. No DA is counted for those days here.", "{name} यांपैकी काही दिवस आधीच दुसऱ्या प्रवासात आहेत. त्या दिवसांचा भत्ता इथे मोजला नाही."),
    "of_since": ("Waiting since {day}.", "{day} पासून वाट पाहत आहे."), "of_closes": ("It closes on {day} if nobody answers.", "उत्तर न मिळाल्यास {day} ला बंद होईल."),
    "of_instead_none": ("This person has no manager on the staff list. So you answer.", "स्टाफ यादीत या व्यक्तीचे मॅनेजर नाहीत. म्हणून तुम्ही उत्तर द्या."),
    "of_instead_travels": ("The manager is on this trip too. So you answer.", "मॅनेजरही या प्रवासात आहेत. म्हणून तुम्ही उत्तर द्या."),
    "of_instead_left": ("The manager has left. So you answer.", "मॅनेजर आता कामावर नाहीत. म्हणून तुम्ही उत्तर द्या."),
    "of_instead_away": ("The manager is away. So you can answer.", "मॅनेजर रजेवर किंवा बाहेर आहेत. म्हणून तुम्ही उत्तर देऊ शकता."),
    "of_instead_login": ("The manager has no login. So you answer.", "मॅनेजरचे लॉगिन नाही. म्हणून तुम्ही उत्तर द्या."),
    "of_instead_late": ("The manager has not answered in time. So you can answer too.", "मॅनेजरने वेळेत उत्तर दिले नाही. म्हणून तुम्हीही उत्तर देऊ शकता."),
    "of_other_manager": ("One of your people is on this trip. Another manager approves it. You can ask for a change.", "तुमच्या टीममधील व्यक्ती या प्रवासात आहे. मंजुरी दुसरे मॅनेजर देतील. तुम्ही बदल सांगू शकता."),
    "of_approve": ("Approve", "मंजूर करा"), "of_approve_amount": ("Approve {amount}", "{amount} मंजूर करा"), "of_approve_none": ("Approve the trip, no advance", "प्रवास मंजूर करा, अ‍ॅडव्हान्स नाही"),
    "of_change": ("Ask for change", "बदल सांगा"), "of_reject": ("Reject", "नामंजूर करा"), "of_refuse": ("Reject", "नाकारा"), "of_words": ("In your own words (needed for “Other”)", "तुमच्या शब्दांत (“इतर” निवडल्यास गरजेचे)"),
    "of_which_bills": ("Which expenses?", "कोणते खर्च?"),
    "of_take_back": ("Take back approval", "मंजुरी मागे घ्या"), "of_take_back_unpaid": ("No money is paid yet. The request ends.", "अजून पैसे दिलेले नाहीत. विनंती इथेच संपेल."),
    "of_take_back_paid": ("{amount} is already paid. All of it has to come back, or stays for the next trip. No expense and no DA of this trip will count.",
                          "{amount} आधीच दिले आहेत. ते सर्व परत द्यावे लागतील किंवा पुढच्या प्रवासासाठी ठेवावे लागतील. या प्रवासाचा कोणताही खर्च आणि भत्ता धरला जाणार नाही."),
    "of_taken_back": ("The approval was taken back, so the full advance is open.", "मंजुरी मागे घेतली आहे, म्हणून पूर्ण अ‍ॅडव्हान्स बाकी आहे."),
    "of_fix": ("Expenses are not right?", "खर्चात चूक आहे?"), "of_fix_words": ("The team corrects them and sends them again. What is accepted stays accepted.", "टीम दुरुस्त करून पुन्हा पाठवेल. स्वीकारलेले खर्च तसेच राहतील."),
    # days away
    "of_away": ("Days away", "बाहेर असण्याचे दिवस"), "of_away_words": ("On these days the next senior answers instead.", "या दिवसांत पुढचे वरिष्ठ उत्तर देतील."),
    "of_away_row": ("Away: {days}", "बाहेर: {days}"), "of_away_end": ("Back again", "परत आले"), "of_away_set": ("Mark as away", "बाहेर असल्याची नोंद करा"),
    "of_first_day": ("First day", "पहिला दिवस"), "of_last_day": ("Last day", "शेवटचा दिवस"), "of_away_manager": ("A manager is away", "मॅनेजर बाहेर आहेत"),
    "no_of_away_days": ("Pick a last day from today on, at most one year.", "शेवटचा दिवस आज किंवा पुढचा निवडा, जास्तीत जास्त एक वर्ष."),
    # notes, and what was done
    "of_note_own": ("This is your own trip. Somebody else has to answer, pay and check it.", "हा तुमचा स्वतःचा प्रवास आहे. उत्तर, पैसे आणि तपासणी दुसऱ्या कोणीतरी करायची आहे."),
    "of_note_approved": ("You approved this trip, so somebody else of accounts does the rest.", "हा प्रवास तुम्ही मंजूर केला आहे, म्हणून पुढचे काम अकाउंट्समधील दुसऱ्या कोणीतरी करायचे आहे."),
    "of_note_no_person": ("You can only read here. Your login is not tied to a name on the staff list, so the system cannot tell which trips are your own. Ask the appraisal office to tie it.",
                          "तुम्ही इथे फक्त पाहू शकता. तुमचे लॉगिन स्टाफ यादीतील नावाशी जोडलेले नाही, म्हणून तुमचे स्वतःचे प्रवास कोणते ते सिस्टीमला कळत नाही. ते जोडायला अप्रेझल ऑफिसला सांगा."),
    "of_lost": ("This was not saved. Check the network, open the page again and try once more.", "हे सेव्ह झाले नाही. नेटवर्क तपासा, पान पुन्हा उघडा आणि परत प्रयत्न करा."),
    "of_done_approve": ("Approved. The team gets a mail.", "मंजूर केले. टीमला मेल जाईल."), "of_done_change": ("Sent back to the team with the reason.", "कारणासह टीमकडे परत पाठवले."),
    "of_done_reject": ("Not approved. The team gets the reason.", "नामंजूर केले. टीमला कारण कळेल."), "of_done_take_back": ("The approval is taken back.", "मंजुरी मागे घेतली."),
    "of_done_pay": ("The payment is noted. The team gets a mail.", "पेमेंटची नोंद झाली. टीमला मेल जाईल."), "of_done_strike": ("The line is struck out.", "नोंद खोडली."),
    "of_done_again": ("The check is open again.", "तपासणी पुन्हा सुरू झाली."), "of_done_sent_for": ("The expenses are sent. You can check them now.", "खर्च पाठवला. आता तो तपासता येईल."),
    "of_done_finish": ("Checking is finished.", "तपासणी पूर्ण झाली."), "of_done_pass": ("Asked. The person has to say yes first.", "विचारले आहे. आधी त्या व्यक्तीने हो म्हणायला हवे."),
    "of_done_correct": ("The correction is noted.", "दुरुस्तीची नोंद झाली."), "of_done_join": ("The two cities are one now.", "दोन्ही शहरे आता एकच आहेत."),
    # paying
    "of_pay": ("Pay the advance", "अ‍ॅडव्हान्स द्या"), "of_pay_rest": ("Pay the rest", "उरलेली रक्कम द्या"), "of_paid_of": ("{paid} of {approved} is paid.", "{approved} पैकी {paid} दिले आहेत."),
    "of_kept_before": ("Money kept from earlier trips", "आधीच्या प्रवासातून ठेवलेले पैसे"), "of_kept_words": ("Tap it to use it now. Then you pay less. What is not needed stays kept.", "आता वापरायचे असल्यास त्यावर टॅप करा. मग कमी पैसे द्यावे लागतील. जे लागणार नाहीत ते पुढच्या वेळेसाठी राहतील."),
    "of_paid_amount": ("Amount you pay now", "आता देत असलेली रक्कम"), "of_pay_less": ("If you pay less now: why?", "आता कमी देत असल्यास: कारण काय?"), "of_paid_day": ("Date", "तारीख"),
    "of_how": ("How?", "कसे?"), "of_number_if": ("Payment number (if any)", "पेमेंट नंबर (असल्यास)"), "of_mark_paid": ("Mark as paid", "पैसे दिले अशी नोंद करा"),
    "of_no_transfer": ("This only notes the payment. Pay by bank or UPI as usual.", "इथे फक्त नोंद होते. पैसे नेहमीप्रमाणे बँक किंवा UPI ने द्या."),
    "of_not_right": ("Something is not right?", "काही चूक आहे?"), "of_before_words": ("You can do this until the money is paid. After a change the manager answers first again.", "पैसे देईपर्यंत तुम्ही हे करू शकता. बदलानंतर आधी मॅनेजर पुन्हा उत्तर देतील."),
    "of_again": ("This payment number is already noted", "या पेमेंट नंबरची आधीच नोंद आहे"), "of_again_words": ("Look at the payment below. Nothing new is saved yet.", "खालील पेमेंट पाहा. अजून नवीन काहीही सेव्ह झालेले नाही."),
    "of_look": ("Look once more", "एकदा पुन्हा पाहा"), "of_look_yes": ("Yes, close the trip", "हो, प्रवास बंद करा"), "of_look_save": ("Yes, save it", "हो, सेव्ह करा"),
    "of_look_words": ("This closes the trip. After that this line cannot be changed.", "यानंतर प्रवास बंद होईल. मग ही नोंद बदलता येणार नाही."),
    "of_look_waits": ("The trip closes as soon as this person says yes: {name}. After that this line cannot be changed.", "यांचा होकार मिळाला की प्रवास बंद होईल: {name}. मग ही नोंद बदलता येणार नाही."),
    "of_again_no": ("Go back, do not save", "मागे जा, सेव्ह करू नका"), "of_again_yes": ("It is right. Save it with this number", "बरोबर आहे. याच नंबरने सेव्ह करा"),
    "of_amount": ("Amount", "रक्कम"), "of_day": ("Day", "दिवस"), "of_number": ("Payment number", "पेमेंट नंबर"),
    "of_money": ("Money between Shelter and the team", "शेल्टर आणि टीममधील पैसे"), "of_number_also": ("The same payment number is also noted on {numbers}.", "हाच पेमेंट नंबर {numbers} मध्येही आहे."),
    "of_kind_advance": ("Advance paid", "अ‍ॅडव्हान्स दिला"), "of_kind_brought": ("Kept from an earlier trip", "आधीच्या प्रवासातून ठेवलेले"), "of_kind_back": ("Given back", "परत मिळाले"),
    "of_kind_kept": ("Kept for the next trip", "पुढच्या प्रवासासाठी ठेवले"), "of_kind_to_staff": ("Paid to staff", "स्टाफला दिले"),
    "of_kind_later": ("Kept money given back later", "ठेवलेले पैसे नंतर परत मिळाले"),
    "of_kept_later_words": ("If the money is given back after all, note it here. The finished trip does not change.", "हे पैसे नंतर परत मिळाले तर इथे नोंद करा. पूर्ण झालेला प्रवास बदलत नाही."),
    "of_kept_still": ("{name} still keeps {amount} from the trip {number}.", "{name} यांच्याकडे {number} या प्रवासाचे {amount} अजून आहेत."),
    "of_kept_use": ("Use {amount} of it", "त्यातले {amount} वापरा"),
    "of_struck": ("Struck out", "खोडले"), "of_strike": ("This line is wrong: strike it out", "ही नोंद चुकीची आहे: खोडून टाका"), "of_strike_why": ("What is wrong?", "काय चूक आहे?"),
    "of_pass": ("Pass the advance to another person", "अ‍ॅडव्हान्स दुसऱ्या व्यक्तीकडे द्या"),
    "of_pass_words": ("For when the person with the advance cannot finish the trip. The other person says yes first. Then that person sends the expenses and settles with accounts.",
                      "ज्यांच्याकडे अ‍ॅडव्हान्स आहे ते प्रवास पूर्ण करू शकत नसतील तेव्हा. आधी दुसऱ्या व्यक्तीने हो म्हणायचे. मग तीच व्यक्ती खर्च पाठवेल आणि अकाउंट्ससोबत हिशोब करेल."),
    "of_pass_who": ("To whom?", "कोणाकडे?"), "of_pass_amount": ("How much money does this person get?", "या व्यक्तीला किती पैसे मिळतील?"), "of_pass_send": ("Ask this person", "या व्यक्तीला विचारा"),
    "of_pass_stop": ("Do not ask any more", "विचारणे थांबवा"), "of_pass_waits": ("Waiting for {name} to say yes.", "{name} यांच्या होकाराची वाट."),
    # checking
    "of_check": ("Check the expenses", "खर्च तपासा"), "of_bills_sum": ("Expenses", "खर्च"), "of_accept": ("Accept", "स्वीकारा"), "of_undo": ("Undo", "मागे घ्या"),
    "of_accept_all": ("Accept all with a bill and no warning ({n})", "बिल असलेले आणि सूचना नसलेले सर्व स्वीकारा ({n})"), "of_no_expenses": ("There are no expenses, only DA.", "खर्च नाहीत, फक्त रोजचा भत्ता आहे."),
    "of_paid_by": ("Paid by {name}", "{name} यांनी दिले"), "of_for": ("for", "यांच्यासाठी:"), "of_fixed_rate": ("Fixed rate: {amount}", "ठरलेला दर: {amount}"),
    "of_original": ("Original comes after printing", "मूळ कागद प्रिंटनंतर येईल"),
    "of_photo_of": ("Bill of {label}", "{label} चे बिल"), "of_bigger": ("Open bigger", "मोठे उघडा"),
    "of_warn_no_photo": ("The photo is missing.", "फोटो नाही."), "of_warn_same_file": ("The same file is also at {where}.", "हीच फाईल {where} इथेही आहे."),
    "of_warn_same_look": ("A photo that looks the same is at {where}.", "असाच दिसणारा फोटो {where} इथे आहे."), "of_warn_double": ("The same type, day and amount is also at {where}.", "हाच प्रकार, दिवस आणि रक्कम {where} इथेही आहे."),
    "of_warn_before": ("Paid before the trip.", "प्रवासाच्या आधी पैसे दिले."), "of_warn_after": ("This day is after the trip.", "हा दिवस प्रवासानंतरचा आहे."),
    "of_warn_day_no": ("The manager did not approve this day.", "मॅनेजरने हा दिवस मंजूर केला नाही."), "of_warn_day_waits": ("The manager has not answered about this day yet.", "या दिवसाबद्दल मॅनेजरचे उत्तर अजून आलेले नाही."),
    "of_warn_small": ("The photo is small and may be hard to read.", "फोटो लहान आहे, वाचायला अवघड जाऊ शकतो."),
    "of_check_again": ("Open the check again", "तपासणी पुन्हा उघडा"),
    "of_check_again_words": ("For when something was accepted or rejected by mistake. Every expense keeps its mark until you change it. The team gets a mail.",
                             "चुकून काही स्वीकारले किंवा नाकारले असल्यास. तुम्ही बदलेपर्यंत प्रत्येक खर्च आहे तसाच राहतो. टीमला मेल जाईल."),
    "of_send_for": ("Send for them", "त्यांच्या वतीने पाठवा"), "of_gone": ("cannot sign in", "साइन इन करता येत नाही"),
    "of_send_for_words": ("{name} has the advance and cannot sign in any more. You can send the expenses for them, from the last day of the trip on. If somebody else is on the trip, you can also pass the advance to them.",
                          "अ‍ॅडव्हान्स {name} यांच्याकडे आहे आणि त्यांना आता साइन इन करता येत नाही. प्रवासाच्या शेवटच्या दिवसापासून तुम्ही त्यांच्या वतीने खर्च पाठवू शकता. प्रवासात दुसरी व्यक्ती असेल तर अ‍ॅडव्हान्स तिच्याकडेही देता येईल."),
    "of_finish": ("Finish checking", "तपासणी पूर्ण करा"), "of_left_n": ("{n} left to check.", "{n} तपासायचे बाकी."), "of_left_none": ("Every expense is checked.", "सर्व खर्च तपासले."),
    "of_rate_for": ("DA for {name}", "{name} यांचा रोजचा भत्ता (DA)"), "of_rate_words": ("There was no rate when the trip was asked for. Type it for this trip.", "प्रवास मागताना दर नव्हता. या प्रवासासाठी दर लिहा."),
    "of_rate_typed": ("typed by accounts for this trip", "या प्रवासासाठी अकाउंट्सने लिहिलेला"),
    "of_rate_day": ("Amount for one day", "एका दिवसाची रक्कम"),
    # settling
    "of_settle": ("Settle the money", "हिशोब पूर्ण करा"), "of_gave_back": ("Money was given back", "पैसे परत मिळाले"), "of_keep": ("Keep for the next trip", "पुढच्या प्रवासासाठी ठेवा"),
    "of_keep_words": ("The money stays with the person. It is offered when the next advance is paid.", "पैसे त्या व्यक्तीकडेच राहतील. पुढचा अ‍ॅडव्हान्स देताना ते दिसतील."),
    "of_keep_who": ("Who keeps it?", "पैसे कोणाकडे राहतील?"), "of_keep_yes": ("has to say yes", "यांनी हो म्हणायला हवे"), "of_kept_waits": ("Waiting for {name} to say yes: {amount}", "{name} यांच्या होकाराची वाट: {amount}"),
    "of_pay_one": ("Pay all to {name}", "सर्व {name} यांना द्या"), "of_pay_each": ("Pay each person their own part", "प्रत्येकाला त्यांचा वाटा वेगळा द्या"),
    "of_pay_each_words": ("The amounts are worked out from DA, expenses and the money that was handed over in the team.", "रोजचा भत्ता, खर्च आणि टीममध्ये दिलेले पैसे यांवरून रक्कम काढली आहे."),
    "of_papers": ("Original papers", "मूळ कागद"), "of_papers_words": ("Mark a paper when you have it in your hand.", "कागद हातात मिळाला की नोंद करा."), "of_paper_came": ("It has come", "मिळाला"),
    "of_paper_on": ("Came on {day}", "{day} ला मिळाला"), "of_papers_all": ("All of them have come", "सर्व मिळाले"),
    "of_corrections": ("Corrections after closing", "बंद झाल्यानंतरच्या दुरुस्त्या"), "of_correct_words": ("The trip stays as it was closed. A mistake is put right with a new entry.", "बंद झालेला प्रवास बदलत नाही. चूक नवीन नोंदीने दुरुस्त होते."),
    "of_correct": ("Add a correction", "दुरुस्ती लिहा"), "of_type": ("Type of expense", "खर्चाचा प्रकार"), "of_sign": ("More or less?", "जास्त की कमी?"), "of_sign_more": ("More was spent", "खर्च जास्त झाला"),
    "of_sign_less": ("Less was spent", "खर्च कमी झाला"), "of_no_money": ("No money moved", "पैसे दिले-घेतले नाहीत"), "of_correct_why": ("Why?", "कारण काय?"),
    # settings: words used on several pages
    "of_rules": ("Rules", "नियम"), "of_rates": ("Rates", "दर"), "of_places": ("Cities", "शहरे"), "of_works": ("Work", "काम"), "of_people": ("People", "माणसे"), "of_guide": ("Guide", "मार्गदर्शन"),
    "of_name": ("Name", "नाव"), "of_name_en": ("Name in English", "इंग्रजी नाव"), "of_name_mr": ("Name in Marathi", "मराठी नाव"), "of_offered": ("Offered for new trips", "नवीन प्रवासासाठी दिसते"),
    "of_offered_words": ("With “No” it stays on old trips and is not offered for new ones.", "“नाही” निवडल्यास जुन्या प्रवासांत राहते, नवीन प्रवासात दिसत नाही."),
    "of_missing": ("missing", "लिहिलेले नाही"), "of_trips": ("Trips", "प्रवास"), "of_team": ("Team", "टीम"), "of_manager": ("Manager", "मॅनेजर"), "of_login": ("Login", "लॉगिन"), "of_show": ("Show", "दाखवा"),
    "of_when": ("When", "कधी"), "of_what": ("What", "काय"), "of_changes": ("Last changes of the settings", "सेटिंग्जमधील शेवटचे बदल"),
    "of_log_set_rules": ("Rules changed", "नियम बदलले"), "of_log_set_rate": ("Rate added", "दर जोडला"), "of_log_set_rate_off": ("Rate removed", "दर काढला"), "of_log_set_rates_file": ("Rates from Excel", "Excel मधून दर"),
    "of_log_set_works_file": ("Work from Excel", "Excel मधून कामे"), "of_log_set_place": ("City saved", "शहर सेव्ह झाले"), "of_log_set_work": ("Work saved", "काम सेव्ह झाले"), "of_log_set_join": ("Cities joined", "शहरे एकत्र केली"),
    "of_log_set_away": ("Marked as away", "बाहेर असल्याची नोंद"), "of_log_set_back": ("Back again", "परत आल्याची नोंद"),
    "of_log_access_given": ("Access given", "प्रवेश दिला"), "of_log_access_taken": ("Access taken back", "प्रवेश काढला"),
    # the rules
    "of_rule_next_level_hours": ("After how many hours may the next senior answer too?", "किती तासांनी पुढचे वरिष्ठही उत्तर देऊ शकतात?"),
    "of_why_next_level_hours": ("Only where the manager has not answered yet.", "मॅनेजरने अजून उत्तर दिले नसेल तरच."),
    "of_rule_close_days": ("Close a request after how many days?", "विनंती किती दिवसांनी बंद करायची?"), "of_why_close_days": ("Only when nobody answered. The team can send it again.", "कोणीही उत्तर दिले नाही तरच. टीम पुन्हा पाठवू शकते."),
    "of_rule_due_days": ("Working days to send the expenses", "खर्च पाठवण्यासाठी कामाचे दिवस"), "of_why_due_days": ("Counted from the day after the trip.", "प्रवास संपल्यानंतरच्या दिवसापासून मोजतात."),
    "of_rule_edge_day": ("DA for the first and the last day, in percent", "पहिल्या आणि शेवटच्या दिवसाचा भत्ता (DA), टक्क्यांत"), "of_why_edge_day": ("100 is a full day, 50 is half. It counts for new requests and when days change.", "100 म्हणजे पूर्ण दिवस, 50 म्हणजे अर्धा. नवीन विनंतीला आणि दिवस बदलल्यावर लागू होते."),
    "of_rule_before_days": ("Days before the trip on which money may be spent", "प्रवासाच्या किती दिवस आधीचा खर्च चालेल?"), "of_why_before_days": ("For tickets and printing. Trips may also be entered so many days late.", "तिकिटे आणि प्रिंटिंगसाठी. प्रवासाची नोंदही इतक्या दिवसांपर्यंत उशिरा करता येते."),
    "of_rule_saturday_works": ("Is Saturday a working day?", "शनिवार कामाचा दिवस आहे का?"), "of_why_saturday_works": ("For the last day on which the expenses are due.", "खर्च पाठवण्याची शेवटची तारीख ठरवण्यासाठी."),
    "of_rule_second_advance": ("May somebody ask for a new advance while an old one is open?", "जुना हिशोब बाकी असताना नवीन अ‍ॅडव्हान्स मागता येईल का?"), "of_why_second_advance": ("With “Yes” the manager and accounts see a warning.", "“हो” असल्यास मॅनेजर आणि अकाउंट्सना सूचना दिसते."),
    "of_rule_paper_always": ("Does the original of every bill have to come?", "प्रत्येक मूळ बिल यायलाच हवे का?"), "of_why_paper_always": ("With “No”, only the papers that the team wants to attach have to come.", "“नाही” असल्यास टीमने जोडणार असे सांगितलेलेच कागद यायला हवेत."),
    "of_rule_home": ("Where do trips usually start?", "प्रवास सहसा कुठून सुरू होतो?"), "of_why_home": ("Write it as it stands under Cities.", "“शहरे” मध्ये आहे तसेच लिहा."),
    "of_rule_accounts_email": ("One mail address for accounts", "अकाउंट्ससाठी एक मेल पत्ता"), "of_why_accounts_email": ("Empty: everybody in accounts gets the mails.", "रिकामे ठेवल्यास अकाउंट्समधील सर्वांना मेल जातात."),
    "of_rule_work_domain": ("Ending of Shelter's own mail addresses", "शेल्टरच्या मेल पत्त्याचा शेवटचा भाग"), "of_why_work_domain": ("Other addresses are private: those people get a copy of their own, and nobody sees the address.", "इतर पत्ते खाजगी आहेत: त्यांना वेगळी प्रत जाते आणि पत्ता कोणाला दिसत नाही."),
    "no_of_number": ("Write a number from {least} to {most}.", "{least} ते {most} मधील संख्या लिहा."), "no_of_next_level_first": ("The next senior has to be able to answer before the request closes.", "विनंती बंद होण्याआधी पुढच्या वरिष्ठांना उत्तर देता यायला हवे."),
    "no_of_email": ("This is not a mail address.", "हा मेल पत्ता बरोबर नाही."),
    # rates
    "of_rate_da": ("Daily money (DA)", "रोजचा भत्ता (DA)"), "of_rate_fare": ("Fare between cities", "शहरांमधील भाडे"), "of_rate_local": ("Auto and bus for a day", "एका दिवसाची रिक्षा आणि बस"),
    "of_exact_1": ("The most exact rate wins: first a rate for the person, then for the team, then for everybody.", "सर्वात नेमका दर धरला जातो: आधी त्या व्यक्तीचा, मग टीमचा, मग सर्वांचा."),
    "of_exact_2": ("Each time a rate for this city comes before a rate for every city.", "प्रत्येक वेळी आधी त्या शहराचा दर, मग सर्व शहरांचा दर पाहिला जातो."),
    "of_which_rate": ("Which rate counts?", "कोणता दर धरला जातो?"), "of_try": ("Try it", "पाहा"), "of_person": ("Person", "व्यक्ती"), "of_city": ("City", "शहर"), "of_from": ("From", "कुठून"), "of_mode": ("By", "कशाने"),
    "of_any_mode": ("any way", "कशानेही"), "of_every_city": ("every city", "सर्व शहरे"), "of_everybody": ("everybody", "सर्वजण"), "of_team_of": ("team {name}", "टीम {name}"), "of_for_whom": ("For whom", "कोणासाठी"),
    "of_starts": ("Starts on", "कधीपासून"), "of_from_day": ("from {day}", "{day} पासून"), "of_coming": ("later", "पुढे लागू"), "of_older": ("Older rates", "जुने दर"), "of_no_rates": ("No rates yet. Trips work without them: the team types the amounts.", "अजून दर नाहीत. त्यांच्याशिवायही प्रवास करता येतो: टीम रक्कम लिहिते."),
    "of_new_amount": ("New amount for this rate", "या दराची नवीन रक्कम"), "of_new_amount_words": ("The old rate stays for older trips. The new one counts for trips that begin on this day or later.", "जुन्या प्रवासांसाठी जुना दर राहील. या दिवशी किंवा नंतर सुरू होणाऱ्या प्रवासांना नवीन दर लागेल."),
    "of_add_rate": ("Add a rate", "दर जोडा"), "of_kind": ("What is it for?", "कशासाठी?"), "of_only_team": ("Only for this team", "फक्त या टीमसाठी"), "of_only_person": ("Only for this person", "फक्त या व्यक्तीसाठी"),
    "of_many_rates": ("Many rates at once", "एकाच वेळी अनेक दर"), "of_many_words": ("Fill the Excel template and upload it. You see every row before anything is saved.", "Excel नमुना भरा आणि अपलोड करा. सेव्ह होण्याआधी प्रत्येक ओळ दिसेल."),
    "of_template": ("Download the template", "नमुना डाउनलोड करा"), "of_upload": ("Upload Excel", "Excel अपलोड करा"), "of_many_works": ("Much work at once", "एकाच वेळी अनेक कामे"),
    "no_of_day": ("Write the day like 31/1/2027.", "तारीख अशी लिहा: 31/1/2027."), "no_of_kind": ("The kind is DA, Fare or Local.", "प्रकार DA, Fare किंवा Local असावा."), "no_of_mode": ("By is Train, Bus, Car, Flight or Auto.", "By मध्ये Train, Bus, Car, Flight किंवा Auto लिहा."),
    "no_of_two_cities": ("Pick two different cities.", "दोन वेगळी शहरे निवडा."), "no_of_only_fare": ("From and By are only for a fare.", "From आणि By फक्त भाड्यासाठी आहेत."),
    "no_of_only_da": ("A team or a person can have a rate of their own only for DA.", "टीम किंवा व्यक्तीसाठी वेगळा दर फक्त DA चा असतो."), "no_of_one_owner": ("Pick a team or a person, not both.", "टीम किंवा व्यक्ती निवडा, दोन्ही नाही."),
    "no_of_own_rate": ("Somebody else in accounts has to set a rate that is only for you.", "फक्त तुमच्यासाठी असलेला दर अकाउंट्समधील दुसऱ्या कोणीतरी ठरवायचा."),
    "no_of_rate_there": ("There is already a rate of {amount} from this day. Pick a later day.", "या दिवसापासून {amount} हा दर आधीच आहे. नंतरचा दिवस निवडा."),
    "no_of_later_day": ("The new amount has to start later than the one before.", "नवीन रक्कम आधीच्या दरानंतरच्या दिवसापासून सुरू व्हायला हवी."),
    "no_of_rate_used": ("A trip uses this rate, so it stays. Add a new amount with “Change”.", "एका प्रवासात हा दर वापरला आहे, म्हणून तो राहील. “बदला” वर टॅप करून नवीन रक्कम लिहा."),
    # Excel
    "of_file_rates": ("Rates from Excel", "Excel मधून दर"), "of_file_works": ("Work from Excel", "Excel मधून कामे"), "of_file_1": ("1. Pick the file", "1. फाईल निवडा"), "of_file_2": ("2. Look at it, then save", "2. पाहा आणि सेव्ह करा"),
    "of_file_words": ("Use the template. All rows are saved together, or none.", "नमुना वापरा. सर्व ओळी एकदम सेव्ह होतात, नाहीतर एकही नाही."), "of_pick_file": ("Excel file (.xlsx)", "Excel फाईल (.xlsx)"),
    "of_check_file": ("Check the file", "फाईल तपासा"), "of_file_wrong": ("{n} rows are not right. Nothing is saved. Correct them in the file and check it again.", "{n} ओळींमध्ये चूक आहे. काहीही सेव्ह झाले नाही. फाईलमध्ये दुरुस्त करा आणि पुन्हा तपासा."),
    "of_file_save": ("Save all {n} rows", "सर्व {n} ओळी सेव्ह करा"), "of_file_bad": ("This file cannot be used: {text}", "ही फाईल वापरता येत नाही: {text}"), "of_file_saved": ("Saved: {added} new, {changed} changed.", "सेव्ह झाले: {added} नवीन, {changed} बदलले."),
    "of_row": ("Row", "ओळ"), "of_happens": ("What happens", "काय होईल"), "of_will_add": ("is added", "जोडले जाईल"), "of_will_change": ("is changed", "बदलेल"), "of_will_same": ("is there already", "आधीच आहे"), "of_new_city": ("new city: {name}", "नवीन शहर: {name}"),
    "no_of_file_changed": ("Something changed since the check. Look at the list again.", "तपासल्यानंतर काहीतरी बदलले. यादी पुन्हा पाहा."), "no_of_row_twice": ("This is the same as row {n}.", "ही ओळ {n} सारखीच आहे."),
    "no_of_no_team": ("There is no team {name}.", "{name} नावाची टीम नाही."), "no_of_no_person": ("There is nobody called {name} on the staff list.", "स्टाफ यादीत {name} नावाचे कोणी नाही."),
    "no_of_two_people": ("More than one person is called {name}. Add this rate on the page Rates.", "{name} नावाच्या एकापेक्षा जास्त व्यक्ती आहेत. हा दर “दर” या पानावर जोडा."), "no_of_yes_no": ("Write yes or no.", "yes किंवा no लिहा."),
    "no_of_name": ("Write a name.", "नाव लिहा."), "no_of_long": ("This is too long. At most {n} letters.", "हे खूप लांब आहे. जास्तीत जास्त {n} अक्षरे."),
    # cities, works, people
    "of_add_place": ("Add a city", "शहर जोडा"), "of_no_places": ("No cities yet. The team can add one while asking for a trip.", "अजून शहरे नाहीत. प्रवास मागताना टीम शहर जोडू शकते."),
    "of_places_words": ("The team can add a city while asking for a trip. Here you correct names and join a city that was typed twice.", "प्रवास मागताना टीम शहर जोडू शकते. इथे नावे दुरुस्त करा आणि दोनदा लिहिलेले शहर एकत्र करा."),
    "of_join": ("Join with another city", "दुसऱ्या शहरासोबत एकत्र करा"), "of_join_words": ("All trips and rates of {name} go to the other city. {name} is then gone. This cannot be undone.", "{name} चे सर्व प्रवास आणि दर दुसऱ्या शहराकडे जातील. मग {name} यादीत राहणार नाही. हे परत बदलता येणार नाही."),
    "of_join_into": ("Which city is the right one?", "बरोबर शहर कोणते?"), "no_of_name_there": ("{name} is already there.", "{name} आधीच आहे."),
    "no_of_join_fare": ("There is a fare between these two cities. Remove it first.", "या दोन शहरांमध्ये भाडे लिहिलेले आहे. आधी ते काढा."), "no_of_join_rates": ("Both cities have a rate from the same day. Remove one of the two first, or keep both cities.", "दोन्ही शहरांचा एकाच दिवसापासूनचा दर आहे. आधी त्यातला एक काढा, किंवा दोन्ही शहरे ठेवा."),
    "of_add_work": ("Add work", "काम जोडा"), "of_no_works": ("No work yet. Until then the team writes what a trip is for.", "अजून कामे नाहीत. तोपर्यंत टीम प्रवासाचे कारण लिहिते."),
    "of_works_words": ("The team picks the work by its name. Project and donor are for the reports.", "टीम कामाचे नाव निवडते. प्रकल्प आणि देणगीदार रिपोर्टसाठी आहेत."), "of_project": ("Project", "प्रकल्प"), "of_donor": ("Donor", "देणगीदार"),
    "of_people_words": ("This is only for reading. The staff list and the logins are kept by the appraisal office.", "हे फक्त पाहण्यासाठी आहे. स्टाफ यादी आणि लॉगिन अप्रेझल ऑफिस सांभाळते."), "of_people_link": ("Open the staff list", "स्टाफ यादी उघडा"),
    "of_mail": ("Mail id", "मेल आयडी"), "of_mail_login": ("from the login", "लॉगिनमधून"), "of_mail_staff": ("from the staff list", "स्टाफ यादीतून"),
    "of_mail_missing": ("missing", "नाही"), "of_mail_bad": ("not valid", "चुकीचा आहे"), "of_mail_all": ("Everybody", "सर्वजण"), "of_mail_only_none": ("Only without a mail id", "फक्त मेल आयडी नसलेले"),
    "of_mail_none_missing": ("Everybody has a mail id.", "सर्वांचा मेल आयडी आहे."),
    "of_mail_words": ("The data team adds or corrects a mail id on the login. Only where the login has none, the one on the staff list is used.",
                      "मेल आयडी डेटा टीम लॉगिनमध्ये जोडते किंवा दुरुस्त करते. लॉगिनमध्ये नसेल तरच स्टाफ यादीतला वापरला जातो."),
    "of_people_stuck": ("Nobody can answer requests of these people. Ask the appraisal office to set a manager with a login, or the site office to give somebody the travel access “Management”.",
                        "या व्यक्तींच्या विनंतीला कोणीही उत्तर देऊ शकत नाही. लॉगिन असलेले मॅनेजर जोडायला अप्रेझल ऑफिसला सांगा, किंवा कोणाला तरी “Management” अधिकार द्यायला साइट ऑफिसला सांगा."),
    "of_no_login_n": ("Without a login: {n}. They cannot open Travel.", "लॉगिन नसलेले: {n}. ते प्रवास उघडू शकत नाहीत."), "of_no_answerer": ("nobody can answer", "उत्तर देणारे नाही"), "of_rate_in": ("Show the DA for this city", "या शहराचा भत्ता (DA) दाखवा"),
    # the guide: the first line is the heading
    "of_guide_way": (
        "The way of a trip\n"
        "The team asks for an advance. The manager answers first.\n"
        "After the yes, accounts pays and notes the payment.\n"
        "The team adds the expenses, on the trip or after it, and sends them.\n"
        "Accounts checks each expense. Then the money is settled and the trip closes.\n"
        "Nobody answers, pays or checks their own trip. Whoever approved a trip does not also pay and check it, unless nobody else of accounts can.",
        "प्रवासाचा मार्ग\n"
        "टीम अ‍ॅडव्हान्स मागते. आधी मॅनेजर उत्तर देतात.\n"
        "मंजुरीनंतर अकाउंट्स पैसे देते आणि त्याची नोंद करते.\n"
        "टीम प्रवासात किंवा नंतर खर्च लिहिते आणि पाठवते.\n"
        "अकाउंट्स प्रत्येक खर्च तपासते. मग हिशोब पूर्ण होतो आणि प्रवास बंद होतो.\n"
        "स्वतःच्या प्रवासाला कोणीही स्वतः उत्तर, पैसे किंवा तपासणी देत नाही. ज्यांनी प्रवास मंजूर केला ते पैसे देणे आणि तपासणी करत नाहीत, अकाउंट्समध्ये दुसरे कोणी नसेल तरच करतात."),
    "of_guide_manager": (
        "For managers\n"
        "Open “To approve”. Each card shows who, where, which days, how much and why.\n"
        "Tap “Approve”. Or tap “Ask for change” or “Reject” and pick a reason.\n"
        "More days and one more person are asked in the same place.\n"
        "An approval can be taken back. If money was paid already, all of it is then open.\n"
        "While accounts checks the expenses, you can still ask the team for a change.",
        "मॅनेजरसाठी\n"
        "“मंजुरीसाठी” उघडा. प्रत्येक कार्डवर कोण, कुठे, कोणते दिवस, किती पैसे आणि कारण दिसते.\n"
        "“मंजूर करा” वर टॅप करा. किंवा “बदल सांगा” किंवा “नामंजूर करा” वर टॅप करून कारण निवडा.\n"
        "जास्त दिवस आणि आणखी एक व्यक्ती यांची मंजुरीही इथेच दिसते.\n"
        "मंजुरी मागे घेता येते. पैसे आधीच दिले असतील तर ती सर्व रक्कम बाकी राहते.\n"
        "अकाउंट्स खर्च तपासत असताना तुम्ही टीमला बदल सांगू शकता."),
    "of_guide_away": (
        "When the manager is away\n"
        "On the page “To approve”, mark the days on which you are away. The next senior then answers.\n"
        "Without a mark, the next senior can answer too after the hours set under “Rules” (24 at first).\n"
        "A request that nobody answers closes by itself after some days. The team can send it again.\n"
        "Where no senior can answer, somebody with the travel access “Management” does.",
        "मॅनेजर नसतील तेव्हा\n"
        "“मंजुरीसाठी” या पानावर तुम्ही बाहेर असण्याचे दिवस लिहा. मग पुढचे वरिष्ठ उत्तर देतील.\n"
        "नोंद नसेल तरी “नियम” मध्ये ठरवलेल्या तासांनंतर (सुरुवातीला 24) पुढचे वरिष्ठही उत्तर देऊ शकतात.\n"
        "कोणीही उत्तर दिले नाही तर विनंती काही दिवसांनी आपोआप बंद होते. टीम ती पुन्हा पाठवू शकते.\n"
        "वरिष्ठांपैकी कोणीही उत्तर देऊ शकत नसेल तर “Management” अधिकार असलेली व्यक्ती उत्तर देते."),
    "of_guide_accounts": (
        "For accounts: paying\n"
        "Open “Accounts” and then “To pay”. Pay by bank, UPI or cash as usual.\n"
        "Then note the amount, the date and the payment number on the trip.\n"
        "Money that the person kept from an earlier trip is shown there. Tap it to use it.\n"
        "Less than approved needs a reason. The rest can be paid later.\n"
        "Before the payment you can also ask for a change or reject.",
        "अकाउंट्ससाठी: पैसे देणे\n"
        "“अकाउंट्स” आणि मग “पैसे द्यायचे” उघडा. नेहमीप्रमाणे बँक, UPI किंवा रोख पैसे द्या.\n"
        "मग प्रवासात रक्कम, तारीख आणि पेमेंट नंबर लिहा.\n"
        "आधीच्या प्रवासातून ठेवलेले पैसे तिथे दिसतात. वापरायचे असल्यास त्यावर टॅप करा.\n"
        "मंजूर रकमेपेक्षा कमी दिल्यास कारण लागते. उरलेली रक्कम नंतर देता येते.\n"
        "पैसे देण्याआधी तुम्ही बदल सांगू शकता किंवा नामंजूर करू शकता."),
    "of_guide_check": (
        "For accounts: checking\n"
        "Open “To check”. Look at each bill and tap “Accept” or “Reject”.\n"
        "A yellow line is a warning: for example the same photo on another trip, or a day before the trip. You decide.\n"
        "“Accept all with a bill and no warning” takes only expenses that nobody has looked at yet, and no bill that still has to come on paper.\n"
        "If the team has to correct something, tap “Ask for change” and mark the expenses.\n"
        "When everything is checked, tap “Finish checking”.",
        "अकाउंट्ससाठी: तपासणी\n"
        "“तपासायचे” उघडा. प्रत्येक बिल पाहा आणि “स्वीकारा” किंवा “नाकारा” वर टॅप करा.\n"
        "पिवळी ओळ म्हणजे सूचना: उदाहरणार्थ, तोच फोटो दुसऱ्या प्रवासात आहे किंवा दिवस प्रवासाच्या आधीचा आहे. निर्णय तुमचा.\n"
        "“बिल असलेले आणि सूचना नसलेले सर्व स्वीकारा” फक्त न तपासलेल्या खर्चांना लागू होते; कागदावर यायच्या बिलांना नाही.\n"
        "टीमने काही दुरुस्त करायचे असल्यास “बदल सांगा” वर टॅप करा आणि ते खर्च निवडा.\n"
        "सर्व तपासल्यावर “तपासणी पूर्ण करा” वर टॅप करा."),
    "of_guide_settle": (
        "For accounts: settling\n"
        "Money is left: note that it was given back, or keep it for the next trip.\n"
        "Shelter has to pay: pay all to the person with the advance, or each person their own part.\n"
        "When nothing is open any more, the trip closes by itself and the report is ready. You see the last line once more before that.\n"
        "Kept money that comes back later: note it on the finished trip.\n"
        "Mark the original papers as soon as they have come. This works after closing too.",
        "अकाउंट्ससाठी: हिशोब\n"
        "पैसे उरले असल्यास: परत मिळाल्याची नोंद करा किंवा पुढच्या प्रवासासाठी ठेवा.\n"
        "शेल्टरने पैसे द्यायचे असल्यास: ज्यांच्याकडे अ‍ॅडव्हान्स आहे त्यांना सर्व द्या, किंवा प्रत्येकाला त्यांचा वाटा द्या.\n"
        "काहीही बाकी राहिले नाही की प्रवास आपोआप बंद होतो आणि रिपोर्ट तयार होतो. त्याआधी शेवटची नोंद एकदा पुन्हा दिसते.\n"
        "ठेवलेले पैसे नंतर परत मिळाले तर पूर्ण झालेल्या प्रवासात नोंद करा.\n"
        "मूळ कागद मिळाले की लगेच नोंद करा. प्रवास बंद झाल्यानंतरही नोंद करता येते."),
    "of_guide_tally": (
        "For accounts: every month for Tally\n"
        "Open “Reports”, “Rows for Tally”, and pick the month under “Pick what to show”.\n"
        "Tick “Only trips closed in these dates” and tap “Show”.\n"
        "Download the Excel and enter the rows in Tally, each with its reference.\n"
        "The reference of a row never changes. If it is in Tally already, the row was entered before.",
        "अकाउंट्ससाठी: दर महिन्याला Tally\n"
        "“रिपोर्ट” मधील “Tally साठी नोंदी” उघडा आणि “काय पाहायचे ते निवडा” मध्ये महिना निवडा.\n"
        "“फक्त या तारखांमध्ये पूर्ण झालेले प्रवास” निवडा आणि “दाखवा” वर टॅप करा.\n"
        "Excel डाउनलोड करा आणि प्रत्येक ओळ तिच्या संदर्भासह Tally मध्ये लिहा.\n"
        "ओळीचा संदर्भ कधी बदलत नाही. तो Tally मध्ये आधीच असेल तर त्या ओळीची नोंद झालेली आहे."),
    "of_guide_old": (
        "Advances that are open in the old sheet\n"
        "Whoever has the advance asks for the trip here, with the true days and the amount they got.\n"
        "The days can be as long ago as “Days before the trip on which money may be spent” under Settings, Rules. Make that number bigger for a while if needed.\n"
        "The manager approves the trip as usual.\n"
        "Do not pay a second time. Only note the payment on the trip, with its real date and number.\n"
        "Then the team adds the expenses and sends them, like for every trip.",
        "जुन्या शीटमधील बाकी अ‍ॅडव्हान्स\n"
        "ज्यांच्याकडे अ‍ॅडव्हान्स आहे त्यांनी इथे प्रवास मागायचा: खरे दिवस आणि मिळालेली रक्कम लिहायची.\n"
        "किती जुने दिवस चालतात ते “सेटिंग्ज” मधील “नियम” मध्ये ठरते: “प्रवासाच्या किती दिवस आधीचा खर्च चालेल?”. गरज असल्यास ती संख्या काही काळ वाढवा.\n"
        "मॅनेजर नेहमीप्रमाणे मंजूर करतात.\n"
        "पैसे पुन्हा देऊ नका. प्रवासात फक्त पेमेंटची नोंद करा, खरी तारीख आणि नंबर लिहून.\n"
        "मग टीम नेहमीप्रमाणे खर्च लिहिते आणि पाठवते."),
    "of_guide_people": (
        "People and logins\n"
        "There is one staff list for the appraisal and for travel. The appraisal office keeps it.\n"
        "Everybody signs in with their Shelter username and password.\n"
        "Settings, People shows who has no login, who has no mail id and whose requests nobody can answer.\n"
        "Who has no mail id gets no mails and sees every step only under Travel. The data team adds the mail id.\n"
        "An accounts login has to be tied to a name on the staff list. Otherwise it can only read.",
        "माणसे आणि लॉगिन\n"
        "अप्रेझल आणि प्रवास या दोन्हींसाठी एकच स्टाफ यादी आहे. ती अप्रेझल ऑफिस सांभाळते.\n"
        "प्रत्येकजण स्वतःच्या शेल्टर युजरनेम आणि पासवर्डने साइन इन करतो.\n"
        "“सेटिंग्ज” मधील “माणसे” या पानावर कोणाचे लॉगिन नाही, कोणाचा मेल आयडी नाही आणि कोणाच्या विनंतीला उत्तर देणारे नाही ते दिसते.\n"
        "मेल आयडी नसेल तर मेल जात नाहीत आणि प्रत्येक टप्पा फक्त “प्रवास” मध्ये दिसतो. मेल आयडी डेटा टीम जोडते.\n"
        "अकाउंट्सचे लॉगिन स्टाफ यादीतील नावाशी जोडलेले असावे. नाहीतर फक्त पाहता येते."),
    "of_guide_wrong": (
        "When something goes wrong\n"
        "“Somebody changed this while you were looking”: read the page again, then decide.\n"
        "A wrong payment line: strike it out on the trip with the reason, and note the right one. The old line stays readable.\n"
        "A wrong “Accept” or “Reject”: tap “Undo”. After “Finish checking”, tap “Open the check again” first; that works until money is noted.\n"
        "A mistake on a finished trip: add a correction. The trip itself does not change.\n"
        "The person with the advance cannot finish: pass the advance to another person of the trip. If they cannot sign in any more, you can also send the expenses for them.\n"
        "There is no DA rate: type it on the trip, and add it under Rates for the next trips.",
        "काही चुकल्यास\n"
        "“तुम्ही पाहत असताना यात बदल झाला” असे दिसल्यास पान पुन्हा वाचा आणि मग ठरवा.\n"
        "पेमेंटची चुकीची नोंद: प्रवासात कारण लिहून ती खोडा आणि बरोबर नोंद करा. जुनी नोंद वाचता येते.\n"
        "चुकून “स्वीकारा” किंवा “नाकारा” दाबल्यास: “मागे घ्या” वर टॅप करा. तपासणी पूर्ण केली असल्यास आधी “तपासणी पुन्हा उघडा” वर टॅप करा; पैशांची नोंद होईपर्यंत हे करता येते.\n"
        "पूर्ण झालेल्या प्रवासात चूक: दुरुस्ती लिहा. प्रवास स्वतः बदलत नाही.\n"
        "ज्यांच्याकडे अ‍ॅडव्हान्स आहे ते पूर्ण करू शकत नसतील तर अ‍ॅडव्हान्स प्रवासातील दुसऱ्या व्यक्तीकडे द्या. त्यांना साइन इन करता येत नसेल तर तुम्ही त्यांच्या वतीने खर्च पाठवू शकता.\n"
        "DA चा दर नसल्यास: प्रवासात तो लिहा आणि पुढच्या प्रवासांसाठी “दर” मध्ये जोडा."),
    "of_guide_set_up": (
        "Before the first trip\n"
        "Look at Settings, Rules.\n"
        "Add the rates, one by one or from Excel. Travel works without rates too.\n"
        "Add the work with project and donor, so that the reports can count them.\n"
        "Look at Settings, People: everybody needs a login and a manager.\n"
        "A rate is never changed. Add a new amount with its first day, so older trips stay as they were.",
        "पहिल्या प्रवासाआधी\n"
        "“सेटिंग्ज” मधील “नियम” पाहा.\n"
        "दर एकेक करून किंवा Excel मधून जोडा. दर नसले तरी प्रवास करता येतो.\n"
        "प्रकल्प आणि देणगीदारासह कामे जोडा, म्हणजे रिपोर्टमध्ये ती मोजली जातील.\n"
        "“सेटिंग्ज” मधील “माणसे” पाहा: प्रत्येकाचे लॉगिन आणि मॅनेजर हवेत.\n"
        "दर कधीही बदलला जात नाही. नवीन रक्कम तिच्या पहिल्या दिवसासह जोडा, म्हणजे जुने प्रवास तसेच राहतात."),
}
