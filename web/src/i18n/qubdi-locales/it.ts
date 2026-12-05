// Italian text for the Qubdi (server) screens.
export const it = {
    account: {
        errors: {
            invalid_credentials: 'Email o password errata.',
            email_taken: 'Questa email è già registrata.',
            signup_disabled:
                "Gli account sono creati da un amministratore. Chiedi l'accesso al tuo.",
            step_up_required:
                'Inserisci la tua password per continuare: questa azione modifica un altro amministratore.',
            invalid_setup_token:
                'Il token di configurazione non è corretto. Usa il SETUP_TOKEN impostato sul server.',
            setup_token_required:
                'Il server non ha un SETUP_TOKEN: impostane uno (almeno 16 caratteri) e riavvia prima di creare il primo account.',
            invalid_request: 'Controlla i valori inseriti.',
            wrong_password: 'La password attuale non è corretta.',
            invalid_code:
                "Il codice non è corretto. Controlla l'app e riprova.",
            managed_by_qauth:
                'Gli account e le password sono gestiti in QAuth. Rivolgiti al tuo amministratore QAuth.',
            qauth_forbidden:
                'In QAuth non sei amministratore di questa app, quindi non puoi creare persone qui. Rivolgiti al tuo amministratore QAuth.',
            auth_unavailable:
                "L'accesso non è disponibile al momento: QAuth non è raggiungibile. Riprova tra poco.",
            account_exists:
                'Esiste già un account con questo indirizzo. Chiedi a un amministratore di collegarlo.',
            invalid_challenge:
                "L'accesso ha richiesto troppo tempo o ha avuto troppi codici errati. Inserisci di nuovo la password.",
            mfa_code_required:
                'Inserisci il codice della tua app di autenticazione (o un codice di recupero).',
            mfa_unavailable:
                "L'accesso in due passaggi non può essere usato su questo server in questo momento (manca la chiave di cifratura).",
            already_enabled: "L'accesso in due passaggi è già attivo.",
            not_enabled: "L'accesso in due passaggi non è attivo.",
            setup_first: 'Avvia prima la configurazione.',
            cannot_reset_self:
                "Disattiva il tuo accesso in due passaggi dal menu dell'account.",
            weak_password: 'La password non rispetta le regole qui sotto.',
            same_password: 'Scegli una password diversa da quella attuale.',
            password_change_required:
                'Scegli la tua password prima di continuare.',
            forbidden: 'Non hai il permesso di farlo.',
            not_found: 'Non trovato.',
            encryption_not_configured:
                'Questo server non può memorizzare le password (CONNECTION_KEY non è impostata).',
            name_taken: 'Questo nome è già in uso.',
            password_required:
                'Digita di nuovo la password per cambiare host, porta o tipo di una connessione salvata.',
            too_many_attempts:
                'Troppi tentativi falliti. Attendi qualche minuto e riprova.',
            invalid_webhook: "L'URL del webhook non è valido.",
            connection_required: 'Scegli prima una connessione salvata.',
            connection_not_found: 'Questa connessione salvata non esiste.',
            not_configured: 'Salva prima le impostazioni di drift.',
            already_running: 'Un controllo è già in corso.',
            no_project:
                'Apri questo diagramma da un progetto prima di salvarlo sul server.',
            last_admin:
                'Deve esserci almeno un amministratore che può accedere.',
            cannot_disable_self: 'Non puoi disattivare il tuo account.',
            cannot_sign_out_self:
                "Non puoi disconnetterti da qui. Usa Esci nel menu dell'account.",
            invalid_name:
                'Usa lettere o numeri nel nome del progetto: diventa il suo indirizzo web.',
            reserved_name:
                "Questo nome è usato dall'app stessa. Scegline un altro.",
            cannot_delete_self: 'Non puoi eliminare il tuo account.',
            invalid_response:
                "Il server ha inviato una risposta che l'app non riesce a leggere.",
            requestFailed: 'Richiesta non riuscita ({{code}}).',
            locked: 'Qualcun altro sta modificando questo diagramma.',
            lockedBy: '{{holder}} sta modificando questo diagramma.',
            poke_cooldown:
                'Hai appena fatto una richiesta. Attendi qualche minuto prima di riprovare.',
            poke_pending:
                'Qualcuno ha già chiesto a chi sta modificando di uscire. Attendi la risposta, poi riprova.',
            poke_expired: 'Il tempo per questa richiesta è scaduto.',
            poke_answered: 'A questa richiesta è già stata data una risposta.',
            lock_changed:
                'Questo diagramma non è più in modifica da questa pagina.',
            lock_busy:
                'Questo diagramma sta passando di mano in questo momento. Riprova tra un attimo.',
            target_blocked:
                'Questo indirizzo di database non è consentito. Chiedi a un amministratore di consentire il suo host.',
            privileged_login:
                'Questo login di SQL Server è un sysadmin o un db_owner. Usa un login che può solo leggere lo schema.',
            connection_failed:
                'Impossibile connettersi al database. Controlla indirizzo, porta, nome e credenziali.',
            unreachable: 'Impossibile raggiungere il server.',
            invalidDiagram:
                'La copia di questo diagramma sul server non è leggibile.',
        },
        authDialog: {
            twoFactorTitle: 'Autenticazione in due passaggi',
            recoveryDescription:
                'Inserisci uno dei tuoi codici di recupero. Ognuno funziona una sola volta.',
            codeDescription:
                'Inserisci il codice di 6 cifre che la tua app di autenticazione mostra per QBase.',
            verify: 'Verifica',
            useAuthenticator: "Usa invece l'app di autenticazione",
            useRecovery: 'Usa invece un codice di recupero',
            back: 'Indietro',
            signIn: 'Accedi',
            createAdmin: 'Crea account amministratore',
            signInDescription:
                'Accedi per sincronizzare i diagrammi con il tuo server QBase. Gli account sono creati da un amministratore.',
            setupDescription:
                'Questo server non ha ancora utenti. Il primo account diventa il suo amministratore e può creare tutti gli altri.',
            email: 'Email',
            password: 'Password',
            setupToken: 'Token di configurazione',
            setupTokenHint:
                'È il SETUP_TOKEN impostato da chi gestisce il server.',
        },
        accountMenu: {
            signIn: 'Accedi',
            admin: 'Admin',
            adminSuffix: ' (admin)',
            thisProject: 'questo progetto',
            projects: 'Progetti',
            databaseConnections: 'Connessioni al database',
            resync: 'Risincronizza dal database',
            share: 'Condividi',
            members: 'Membri',
            adminPanel: 'Pannello admin',
            changePassword: 'Cambia password',
            twoFactor: 'Autenticazione in due passaggi',
            signOut: 'Esci',
            signOutFailed:
                'Impossibile uscire. Controlla la connessione e riprova.',
            signOutUnsavedTitle: 'Uscire con modifiche non salvate?',
            signOutUnsaved:
                'Alcune modifiche non sono state salvate sul server. Uscendo, la copia conservata in questo browser viene eliminata e le modifiche andranno perse. Uscire comunque?',
            signOutAnyway: 'Esci comunque',
            signOutStay: 'Resta connesso',
        },
        changePassword: {
            forcedTitle: 'Scegli la tua password',
            title: 'Cambia password',
            forcedDescription:
                'Un amministratore ha impostato una password temporanea per il tuo account. Inseriscila come password attuale, poi scegline una che conosci solo tu.',
            description: 'Inserisci la password attuale e scegline una nuova.',
            currentPassword: 'Password attuale',
            newPassword: 'Nuova password',
            factor: 'Codice di autenticazione o di recupero',
            done: 'Password cambiata. Gli altri dispositivi sono stati disconnessi.',
            refreshFailed:
                'La password è stata cambiata, ma la pagina non è riuscita ad aggiornarsi. Ricarica la pagina per continuare.',
            submit: 'Cambia password',
            signOut: 'Esci',
        },
        codeField: {
            recoveryLabel: 'Codice di recupero',
            authenticatorLabel: 'Codice di autenticazione',
            recoveryPlaceholder: 'Codice di recupero',
            digitsPlaceholder: 'Codice di 6 cifre',
        },
        passwordField: {
            show: 'Mostra password',
            placeholder: 'Password',
            rules: 'Regole della password',
            met: ' (rispettata)',
            notMet: ' (non rispettata)',
            rule: {
                min_length: 'Almeno {{length}} caratteri',
                uppercase: 'Una lettera maiuscola',
                number: 'Un numero',
                symbol: 'Un simbolo, come ! o #',
                email: 'Diversa dal tuo indirizzo email',
            },
        },
        signInPrompt: {
            needsSetup:
                "Questo server non ha ancora utenti. Crea l'account amministratore per iniziare.",
            signInSee:
                'Accedi per vedere i tuoi progetti. Gli account sono creati da un amministratore.',
            signInOpen:
                'Accedi per aprire i tuoi progetti. Gli account sono creati da un amministratore.',
            createAdmin: 'Crea account amministratore',
            signIn: 'Accedi',
        },
        sessionEnded:
            "Sei stato disconnesso. Un account può essere connesso solo una volta alla volta, quindi potrebbe aver effettuato l'accesso su un altro dispositivo o browser.",
        poweredBy: 'Realizzato con',
        appShell: {
            needsServer:
                'I progetti richiedono un server QBase. Imposta VITE_QUBDI_BACKEND_URL e accedi per usarli.',
        },
        listPager: {
            defaultNoun: 'elementi',
            none: 'Nessun {{noun}}',
            range: '{{from}}–{{to}} di {{total}} {{noun}}',
            previous: 'Pagina precedente',
            next: 'Pagina successiva',
        },
        searchInput: {
            clear: 'Cancella ricerca',
        },
        userPicker: {
            change: 'Scegli un altro utente',
            placeholder: 'Cerca utenti per email…',
            label: 'Cerca utenti da assegnare',
            matching: 'Utenti corrispondenti',
            loading: 'Caricamento…',
            noMatch: 'Nessun utente corrispondente non ancora assegnato.',
            everyone: 'Tutti sono già assegnati.',
            narrow: ' Scrivi di più per restringere la ricerca.',
        },
        members: {
            title: 'Membri',
            fromProject:
                "L'accesso a questo diagramma deriva dal suo progetto. Chiedi a un amministratore di cambiare chi può aprirlo o modificarlo.",
            description:
                'I proprietari e gli editor possono modificare. I visualizzatori possono solo leggere.',
            syncFirst:
                'Sincronizza prima questo diagramma con il server per vedere chi ha accesso.',
        },
        twoFactor: {
            title: 'Autenticazione in due passaggi',
            codesTitle: 'Salva i tuoi codici di recupero',
            codesDescription:
                'Ogni codice funziona una volta, se perdi il telefono. Sono mostrati solo ora.',
            description:
                "Quando accedi, richiedi un codice da un'app sul telefono, oltre alla password.",
            loading: 'Caricamento…',
            unavailable:
                "L'accesso in due passaggi non è disponibile su questo server. Chi lo gestisce può attivarlo impostando una chiave di cifratura (SECRETS_KEY).",
            authenticatorApps:
                'Google Authenticator, Microsoft Authenticator, Authy, 1Password o qualsiasi altra app di autenticazione',
            offText:
                'È <strong>disattivato</strong>. Attivalo e una password rubata da sola non basterà a entrare nel tuo account.',
            setUp: 'Configura',
            stepInstall: 'Installa {{apps}} sul telefono.',
            stepScan:
                "Inquadra questo codice con l'app, oppure scegli “inserisci una chiave” e digita la chiave qui sotto.",
            qrAlt: 'Codice QR per la tua app di autenticazione',
            stepType: "Digita il codice di 6 cifre che l'app mostra ora.",
            stepPassword: 'Digita la tua password per confermare che sei tu.',
            turnOn: 'Attiva',
            cancel: 'Annulla',
            recoveryCodes: 'Codici di recupero',
            copied: 'Copiato',
            copy: 'Copia',
            download: 'Scarica',
            savedLabel: 'Ho salvato questi codici',
            savedText: 'Ho salvato questi codici in un posto sicuro',
            done: 'Fatto',
            onText: 'È <strong>attivo</strong>{{since}}. {{left}}',
            since: ' dal {{time}}',
            codesLeft_one: 'Hai {{count}} codice di recupero non usato.',
            codesLeft_other: 'Hai {{count}} codici di recupero non usati.',
            renewCodes: 'Crea nuovi codici di recupero',
            turnOff: 'Disattiva',
            renewHelp:
                "I vecchi codici di recupero smettono di funzionare. Conferma con la tua password e un codice dell'app.",
            disableHelp:
                "Conferma con la tua password e un codice dell'app (o un codice di recupero).",
            password: 'Password',
            factor: 'Codice di autenticazione o di recupero',
            turnOffTwoFactor: 'Disattiva i due passaggi',
            copyFailed:
                'Copia non riuscita. Seleziona i codici e copiali a mano.',
            fileHeader: 'Codici di recupero di QBase',
            fileNote:
                'Ogni codice funziona una volta. Conservali in un posto sicuro.',
        },
        home: {
            roleOwner: 'Admin',
            roleEditor: 'Editor',
            roleViewer: 'Visualizzatore',
            title: 'Progetti',
            description:
                'Ogni progetto è il suo spazio di lavoro. Aprine uno per lavorare sui suoi diagrammi di database.',
            searchPlaceholder: 'Cerca progetti…',
            searchLabel: 'Cerca progetti',
            noMatch: 'Nessun progetto corrisponde a “{{query}}”.',
            empty: 'Ancora nessun progetto',
            adminCreate:
                'Crea il primo progetto nel <anchor>pannello admin</anchor>.',
            notAssigned:
                'Non sei ancora assegnato a nessun progetto. Chiedi a un amministratore di aggiungerti a uno.',
            list: 'Progetti',
            diagrams_one: '{{count}} diagramma',
            diagrams_other: '{{count}} diagrammi',
            noun: 'progetti',
            pageTitle: 'QBase - Progetti',
        },
    },
    adminProjects: {
        projects: {
            newProject: 'Nuovo progetto',
            searchPlaceholder: 'Cerca progetti…',
            searchLabel: 'Cerca progetti',
            sortLabel: 'Ordina i progetti',
            sortHeading: 'Ordina per',
            sortNameAsc: 'Nome (da A a Z)',
            sortNameDesc: 'Nome (da Z ad A)',
            sortNewest: 'Più recenti prima',
            sortOldest: 'Più vecchi prima',
            listLabel: 'Progetti',
            loading: 'Caricamento…',
            noMatch: 'Nessun progetto corrisponde a "{{query}}".',
            none: 'Ancora nessun progetto.',
            members_one: '{{count}} membro',
            members_other: '{{count}} membri',
            diagrams_one: '{{count}} diagramma',
            diagrams_other: '{{count}} diagrammi',
            pagerNoun: 'progetti',
            projectLabel: 'Progetto {{name}}',
            noDescription: 'Nessuna descrizione',
            openWorkspace: 'Apri spazio di lavoro',
            tabMembers: 'Membri',
            tabSettings: 'Impostazioni',
            emptyTitle: 'Ancora nessun progetto',
            emptyBody:
                'Un progetto contiene i diagrammi e decide chi può vederli. Crea il primo, poi scegli le persone.',
            selectPrompt:
                'Seleziona un progetto per gestire chi può accedervi.',
            roleViewer: 'visualizzatore',
            roleEditor: 'editor',
            createdTitle: 'Progetto creato',
            createdBody:
                '{{name}} è pronto. Aggiungi le persone che possono usarlo.',
            addedTitle: 'Aggiunto {{email}}',
            addedBody: 'Come {{role}} in {{project}}.',
            roleChangedTitle: '{{email}} ora è {{role}}',
            removedTitle: 'Rimosso {{email}}',
            removedBody: 'Non ha più accesso a {{project}}.',
            undoAlt: 'Annulla: dai di nuovo accesso a {{email}}',
            undo: 'Annulla',
            savedTitle: 'Modifiche salvate',
            deletedTitle: 'Progetto eliminato',
        },
        members: {
            roleViewer: 'Visualizzatore',
            roleEditor: 'Editor',
            helpEditor: 'Può creare e modificare diagrammi in questo progetto',
            helpViewer: 'Può solo leggere i diagrammi pubblicati',
            intro: 'Gli amministratori hanno sempre accesso completo. Tutti gli altri vedono solo i progetti a cui sono assegnati.',
            addPerson: 'Aggiungi una persona',
            permissionNew: 'Permesso per il nuovo membro',
            assign: 'Assegna',
            assignedUsers: 'Utenti assegnati',
            nobody: 'Nessuno è ancora assegnato. Cerca una persona qui sopra per darle accesso.',
            permissionFor: 'Permesso per {{email}}',
            removeLabel: 'Rimuovi {{email}}',
            remove: 'Rimuovi',
        },
        settings: {
            detailsLabel: 'Dettagli del progetto',
            projectName: 'Nome del progetto',
            description: 'Descrizione',
            descriptionPlaceholder:
                'A cosa servono i diagrammi di questo progetto',
            webAddress:
                'Indirizzo web: <code>{{path}}</code>. Rinominare il progetto lo cambia.',
            saveChanges: 'Salva modifiche',
            discard: 'Scarta',
            deleteLabel: 'Elimina progetto',
            deleteHeading: 'Elimina questo progetto',
            removes:
                'Rimuove definitivamente il progetto, tutti i suoi diagrammi con cronologia e link di condivisione, e le persone che vi erano assegnate.',
            deleteButton: 'Elimina progetto',
            confirmTitle: 'Eliminare il progetto?',
            confirmBody:
                "<strong>{{name}}</strong>, tutti i suoi diagrammi e le assegnazioni dei suoi membri saranno eliminati. L'operazione non può essere annullata.",
            confirmPrompt:
                'Per confermare, digita il nome del progetto: <strong>{{name}}</strong>',
            confirmItsYou:
                'L’eliminazione di un progetto rimuove tutto ciò che contiene. Inserisci la tua password per confermare che sei tu.',
            confirmItsYouCode:
                'L’eliminazione di un progetto rimuove tutto ciò che contiene. Inserisci la tua password e un codice della tua app di autenticazione (o un codice di recupero) per confermare che sei tu.',
            cancel: 'Annulla',
        },
        newProject: {
            title: 'Nuovo progetto',
            description:
                'Un progetto contiene i diagrammi e decide chi può vederli. Sceglierai le persone subito dopo.',
            formLabel: 'Crea progetto',
            name: 'Nome del progetto',
            optionalDescription: 'Descrizione (facoltativa)',
            cancel: 'Annulla',
            create: 'Crea progetto',
        },
        links: {
            revokedTitle: 'Link revocato',
            revokedBody:
                'Il suo indirizzo non apre più il diagramma, per nessuno.',
            title: 'Link di condivisione',
            description:
                "{{title}}. L'indirizzo di un link è mostrato una sola volta, a chi lo ha creato, quindi non può essere elencato qui; il link può essere terminato.",
            close: 'Chiudi',
        },
        diagrams: {
            searchPlaceholder: 'Cerca diagrammi per titolo…',
            searchLabel: 'Cerca diagrammi',
            colDiagram: 'Diagramma',
            colProject: 'Progetto',
            colOwner: 'Proprietario',
            colUpdated: 'Aggiornato',
            colPublished: 'Pubblicato',
            colEditing: 'In modifica',
            colShareLinks: 'Link di condivisione',
            loading: 'Caricamento…',
            noMatch: 'Nessun titolo di diagramma corrisponde a "{{query}}".',
            noMatchInProject:
                'Nessun titolo di diagramma corrisponde a "{{query}}" in {{project}}.',
            projectEmpty: '{{project}} non ha diagrammi.',
            none: 'Non ci sono ancora diagrammi.',
            openInEditor: "Apri nell'editor",
            unknown: 'Sconosciuto',
            deletedUser: 'Utente eliminato',
            never: 'Mai',
            someone: 'Qualcuno',
            noOne: 'Nessuno',
            linksNone: 'Nessuno',
            linksLabel: 'Link di condivisione di {{title}}: {{count}} attivi',
            linksActive: '{{count}} attivi',
            pagerNoun: 'diagrammi',
        },
        overview: {
            updated: 'Aggiornato {{time}}',
            refresh: 'Aggiorna',
            figuresError: 'Impossibile caricare i dati: {{error}}',
            loadingFigures: 'Caricamento dei dati',
            tileUsers: 'Utenti',
            tileProjects: 'Progetti',
            tileDiagrams: 'Diagrammi',
            tileLinks: 'Link di condivisione aperti',
            tileEditing: 'In modifica ora',
            tileDrift: 'Controlli drift, ultime 24 ore',
            usersActive: '{{value}} attivi',
            admins_one: '{{formatted}} admin',
            admins_other: '{{formatted}} admin',
            usersSignedIn: '{{value}} connessi ora',
            diagramsPublished: '{{value}} pubblicati',
            latestTitle: 'Attività recente',
            seeAll: "Vedi tutta l'attività",
            latestError: "Impossibile caricare l'attività recente: {{error}}",
            loading: 'Caricamento…',
            nothing: 'Non è ancora successo nulla.',
            dayAndTime: '{{day}}, {{time}}',
        },
        chart: {
            title: 'Attività, ultimi 7 giorni',
            subtitle: 'Eventi al giorno. I salvataggi non sono conteggiati.',
            view: 'Vista',
            chart: 'Grafico',
            table: 'Tabella',
            events_one: '{{formatted}} evento',
            events_other: '{{formatted}} eventi',
            dayEvents: '{{day}}: {{events}}',
            today: 'Oggi',
            todayTag: 'oggi',
            caption: 'Eventi al giorno',
            colDay: 'Giorno',
            colEvents: 'Eventi',
            summaryNone: 'Non è successo nulla negli ultimi 7 giorni.',
            summary: '{{events}} in 7 giorni.',
            summaryBusiest:
                '{{events}} in 7 giorni, con il picco {{day}} ({{busiest}}).',
        },
        activity: {
            what: 'Cosa',
            kindLabel: 'Tipo di attività',
            who: 'Chi',
            chooseWho: 'Scegli chi lo ha fatto',
            anyone: 'Chiunque',
            everyone: "Mostra l'attività di tutti",
            from: 'Da',
            to: 'A',
            showSaves: 'Mostra ogni salvataggio',
            diagramChip: 'Diagramma: {{label}}',
            showEveryDiagram: 'Mostra ogni diagramma',
            clearFilters: 'Cancella filtri',
            exporting: 'Esportazione…',
            exportCsv: 'Esporta CSV',
            refresh: 'Aggiorna',
            loading: 'Caricamento…',
            noMatch: 'Nulla corrisponde a questi filtri.',
            empty: 'Non è ancora successo nulla.',
            savesHidden:
                ' I salvataggi sono nascosti: spunta "Mostra ogni salvataggio" per includerli.',
            shown: '{{count}} mostrati',
            shownAll: '{{count}} mostrati, cioè tutto',
            loadMore: 'Carica altri',
            exportedTitle: 'Attività esportata',
            exportedTruncated:
                'Le {{rows}} righe più recenti. Altre corrispondevano: restringi le date per ottenere il resto.',
            exportedRows_one: '{{count}} riga salvata come CSV.',
            exportedRows_other: '{{count}} righe salvate come CSV.',
            groupAll: "Tutta l'attività",
            groupUsers: 'Utenti',
            groupProjects: 'Progetti e accessi',
            groupDiagrams: 'Diagrammi',
            groupSharing: 'Link di condivisione',
            groupChecks: 'Drift e lint del database',
            groupExports: 'Esportazioni',
            today: 'Oggi',
            yesterday: 'Ieri',
            showOnlyPerson: 'Mostra solo ciò che ha fatto {{name}}',
            showOnlyDiagram: "Mostra solo l'attività su {{name}}",
        },
        ago: {
            justNow: 'proprio ora',
            rightNow: 'proprio adesso',
            past: '{{unit}} fa',
            future: 'tra {{unit}}',
            second_one: '{{count}} secondo',
            second_other: '{{count}} secondi',
            minute_one: '{{count}} minuto',
            minute_other: '{{count}} minuti',
            hour_one: '{{count}} ora',
            hour_other: '{{count}} ore',
            day_one: '{{count}} giorno',
            day_other: '{{count}} giorni',
            week_one: '{{count}} settimana',
            week_other: '{{count}} settimane',
            month_one: '{{count}} mese',
            month_other: '{{count}} mesi',
            year_one: '{{count}} anno',
            year_other: '{{count}} anni',
        },
        sentence: {
            deletedUser: 'Un utente eliminato',
            deletedDiagram: 'un diagramma eliminato',
            deletedProject: 'un progetto eliminato',
            deletedTarget: 'un utente eliminato',
            deletedConnection: 'una connessione',
            inProject: ' in ',
            accessAnyone: 'chiunque abbia il link',
            accessSignedIn: 'solo utenti connessi',
            accessOff: 'disattivato',
            madeAgo: 'creato {{ago}}',
            details: ' ({{details}})',
            listSeparator: ', ',
            listAnd: '{{list}} e {{last}}',
            changedPassword: 'la password',
            changedAdmin: "l'accesso admin",
            changedStatus: 'lo stato',
            userRegister: ' si è registrato come primo admin',
            userCreate: " ha creato l'account di ",
            userUpdateChanged: ' ha modificato {{what}} di ',
            userUpdate: " ha aggiornato l'account di ",
            userDelete: " ha eliminato l'account di ",
            userDisable: " ha disattivato l'account di ",
            userEnable: " ha attivato l'account di ",
            userSignOutBefore: ' ha disconnesso ',
            userSignOutAfter: ' ovunque',
            userSignIn: " ha effettuato l'accesso",
            userLogout: ' è uscito',
            userSignInFailed:
                ' ha avuto un accesso o un controllo della password non riuscito',
            userPasswordCheckFailed: ' ha digitato una password attuale errata',
            userLocked: ' è stato bloccato per troppi tentativi falliti',
            userPasswordChange: ' ha cambiato la propria password',
            mfaSetup: " ha iniziato a configurare l'accesso in due passaggi",
            mfaEnable: " ha attivato l'accesso in due passaggi",
            mfaDisable: " ha disattivato l'accesso in due passaggi",
            mfaResetCli:
                " ha avuto l'accesso in due passaggi reimpostato dalla riga di comando",
            mfaReset: " ha reimpostato l'accesso in due passaggi di ",
            mfaRecoveryUsed: ' ha usato un codice di recupero',
            mfaRecoveryRenew: ' ha creato nuovi codici di recupero',
            mfaFailed: ' ha inserito un codice a due passaggi errato',
            projectCreate: ' ha creato il progetto ',
            projectUpdate: ' ha modificato il progetto ',
            projectDelete: ' ha eliminato il progetto ',
            projectMemberGave: ' ha dato a ',
            projectMemberAccess: ' accesso come {{role}} a ',
            projectMemberChanged: " ha cambiato l'accesso di ",
            projectMemberTo: ' a ',
            projectMemberRemoveBefore: ' ha rimosso ',
            projectMemberRemoveAfter: ' da ',
            diagramCreate: ' ha creato il diagramma ',
            diagramUpdate: ' ha salvato ',
            diagramDelete: ' ha eliminato il diagramma ',
            diagramPublish: ' ha pubblicato ',
            diagramVersion: ' v{{version}}',
            shareCreate: ' ha creato un link di condivisione per ',
            shareCreateAccess: ' ({{access}})',
            shareUpdate: ' ha modificato un link di condivisione di ',
            shareUpdateAccess: ' in {{access}}',
            shareRevoke: ' ha revocato un link di condivisione di ',
            shareRegenerate:
                ' ha creato un nuovo indirizzo per un link di condivisione di ',
            connectionCreate: ' ha salvato la connessione ',
            connectionUpdate: ' ha modificato la connessione ',
            connectionDelete: ' ha eliminato la connessione ',
            commentCreate: ' ha aggiunto un commento su ',
            commentUpdate: ' ha modificato un commento su ',
            commentResolve: ' ha risolto un commento su ',
            commentDelete: ' ha eliminato un commento su ',
            driftConfigure:
                ' ha modificato le impostazioni di drift del database di ',
            driftCheck: ' ha controllato il drift del database di ',
            driftDismiss: ' ha ignorato il drift del database di ',
            lintConfigure: ' ha modificato le impostazioni di lint di ',
            introspectHost: ' ha letto il database su {{host}}',
            introspect: ' ha letto un database',
            auditExport: ' ha esportato il registro delle attività',
            auditExportRows_one:
                ' ha esportato il registro delle attività ({{count}} riga)',
            auditExportRows_other:
                ' ha esportato il registro delle attività ({{count}} righe)',
            unknownAction: ' ha eseguito {{action}}',
        },
    },
    adminUsers: {
        shell: {
            title: 'QBase - Admin',
            titleWithSection: 'QBase - Admin - {{section}}',
            backToEditor: "Torna all'editor",
            topNavLabel: 'Amministrazione',
            notFound: 'Spiacenti, non riusciamo a trovare quella pagina.',
        },
        nav: {
            ariaLabel: 'Sezioni admin',
        },
        sections: {
            overview: {
                label: 'Panoramica',
                description:
                    "Totali di utenti, progetti, diagrammi e link di condivisione, e l'attività recente.",
            },
            projects: {
                label: 'Progetti',
                description:
                    'Organizza i diagrammi in progetti e scegli chi può accedere a ciascuno.',
            },
            users: {
                label: 'Utenti',
                description:
                    'Crea utenti, scegli chi è admin e attiva o disattiva gli account.',
            },
            diagrams: {
                label: 'Diagrammi',
                description:
                    'Ogni diagramma con il suo progetto, proprietario e link di condivisione, così un link può essere revocato.',
            },
            activity: {
                label: 'Attività',
                description:
                    'Chi ha fatto cosa e quando, dal più recente: pubblicazioni, link di condivisione e modifiche a utenti e progetti.',
            },
        },
        projectFilter: {
            searchPlaceholder: 'Cerca progetti…',
            searchLabel: 'Cerca progetti',
            matchingProjects: 'Progetti corrispondenti',
            loading: 'Caricamento…',
            noMatch: 'Nessun progetto corrispondente.',
            noProjects: 'Non ci sono progetti.',
            narrow: 'Scrivi di più per restringere la ricerca.',
            choose: 'Scegli un progetto',
            all: 'Tutti i progetti',
            showEvery: 'Mostra ogni progetto',
        },
        newUser: {
            title: 'Nuovo utente',
            description:
                'Le persone non possono registrarsi da sole. Crea qui il loro account, poi assegnale ai progetti.',
            formLabel: 'Crea utente',
            email: 'Email',
            temporaryPassword: 'Password temporanea',
            confirmCreate:
                "QAuth crea l'account e chiede quindi la tua password per confermare che sei tu.",
            confirmCreateCode:
                "QAuth crea l'account e chiede quindi la tua password e un codice della tua app di autenticazione (o un codice di recupero).",
            makeAdmin: 'Rendi questo utente un admin',
            cancel: 'Annulla',
            create: 'Crea utente',
        },
        sessions: {
            unknownBrowser: 'Browser sconosciuto',
            browserOn: '{{browser}} su {{system}}',
            title: 'Sessioni',
            description:
                '{{email}}. Un account ha una sola sessione attiva: accedere altrove termina la precedente.',
            loading: 'Caricamento…',
            none: 'Non connesso da nessuna parte.',
            listLabel: 'Sessioni attive',
            signedIn: 'Connesso',
            lastActive: ', ultima attività',
            close: 'Chiudi',
            signOutEverywhere: 'Esci ovunque',
            signedOutTitle: 'Disconnesso',
            alreadySignedOutTitle: 'Già disconnesso',
            signedOutDescription: '{{email}} è stato disconnesso ovunque.',
            notSignedInDescription: '{{email}} non era connesso.',
        },
        users: {
            bulkEnabled_one: 'Attivato {{count}} utente',
            bulkEnabled_other: 'Attivati {{count}} utenti',
            bulkDisabled_one: 'Disattivato {{count}} utente',
            bulkDisabled_other: 'Disattivati {{count}} utenti',
            bulkDeleted_one: 'Eliminato {{count}} utente',
            bulkDeleted_other: 'Eliminati {{count}} utenti',
            nothingToChange: 'Nulla da cambiare',
            nothingToChangeDescription:
                'Erano già in quello stato, oppure non esistono più.',
            leftAsTheyWere_one: "{{count}} account lasciato com'era.",
            leftAsTheyWere_other: "{{count}} account lasciati com'erano.",
            createdTitle: 'Utente creato',
            createdDescription:
                '{{email}} può accedere ora. Assegnalo ai progetti.',
            searchPlaceholder: 'Cerca utenti per email…',
            searchLabel: 'Cerca utenti',
            newUser: 'Nuovo utente',
            filterByStatus: 'Filtra per stato',
            filterAll: 'Tutti',
            filterActive: 'Attivi',
            filterDisabled: 'Disattivati',
            selected: '{{count}} selezionati',
            bulkToolbar: 'Azioni per gli utenti selezionati',
            enableSelected: 'Attiva gli utenti selezionati',
            disableSelected: 'Disattiva gli utenti selezionati',
            deleteSelected: 'Elimina gli utenti selezionati',
            enable: 'Attiva',
            disable: 'Disattiva',
            delete: 'Elimina',
            clearSelection: 'Cancella selezione',
            selectAll: 'Seleziona tutti gli utenti di questa pagina',
            colEmail: 'Email',
            colRole: 'Ruolo',
            colStatus: 'Stato',
            colLastSignIn: 'Ultimo accesso',
            colProjects: 'Progetti',
            colActions: 'Azioni',
            loading: 'Caricamento…',
            noMatch: 'Nessun utente corrisponde a "{{query}}".',
            noActive: 'Nessun utente attivo.',
            noDisabled: 'Nessun utente disattivato.',
            noUsers: 'Ancora nessun utente.',
            selectUser: 'Seleziona {{email}}',
            cannotSelectSelf: 'Non puoi selezionare te stesso',
            you: '(tu)',
            admin: 'Admin',
            member: 'Membro',
            active: 'Attivo',
            disabled: 'Disattivato',
            twoFactorBadge: '2FA',
            twoFactorHint:
                "Accede con un'app di autenticazione oltre alla password",
            never: 'Mai',
            signedInNow: 'Connesso',
            adminRemoved: 'Admin rimosso',
            madeAdmin: 'Reso admin',
            removeAdmin: 'Rimuovi admin',
            makeAdmin: 'Rendi admin',
            makeAdminTitle: 'Rendere questa persona un amministratore?',
            makeAdminDescription:
                '{{email}} potrà fare tutto ciò che fa un amministratore: gestire utenti, progetti e tutti i diagrammi.',
            confirmGrant:
                'Questo dà a qualcuno tutti i diritti di amministratore. Inserisci la tua password per confermare che sei tu.',
            confirmGrantCode:
                'Questo dà a qualcuno tutti i diritti di amministratore. Inserisci la tua password e un codice della tua app di autenticazione (o un codice di recupero) per confermare che sei tu.',
            userDisabled: 'Utente disattivato',
            userEnabled: 'Utente attivato',
            resetPasswordOf: 'Reimposta la password di {{email}}',
            resetPassword: 'Reimposta password',
            resetTwoFactorOf: 'Reimposta i due passaggi di {{email}}',
            resetTwoFactorHint: 'Reimposta i due passaggi (telefono perso)',
            sessionsOf: 'Sessioni di {{email}}',
            sessions: 'Sessioni',
            useSignOut: "Usa Esci nel menu dell'account",
            deleteOf: 'Elimina {{email}}',
            deleteUserHint: 'Elimina utente',
            deleteUserConfirm: 'Elimina utente',
            cannotDeleteSelf: 'Non puoi eliminare te stesso',
            pagerNoun: 'utenti',
            resetDescription:
                'Imposta una nuova password per {{email}}. Sarà disconnesso ovunque.',
            passwordChanged: 'Password cambiata',
            signedOutEverywhere: '{{email}} è stato disconnesso ovunque.',
            newPassword: 'Nuova password',
            setPassword: 'Imposta password',
            deleteTitle: "Eliminare l'utente?",
            deleteDescription:
                "{{email}} perderà subito l'accesso. I diagrammi che ha creato restano nei loro progetti e diventano tuoi.",
            cancel: 'Annulla',
            userDeleted: 'Utente eliminato',
            resetMfaTitle: "Reimpostare l'accesso in due passaggi?",
            resetMfaDescription:
                "{{email}} sarà disconnesso ovunque e potrà poi accedere con la sola password. Usalo quando ha perso il telefono e i codici di recupero. Può configurarlo di nuovo dal menu dell'account.",
            resetMfaAction: 'Reimposta i due passaggi',
            confirmItsYou:
                'Questa azione modifica un altro amministratore. Inserisci la tua password per confermare che sei tu.',
            confirmItsYouCode:
                'Questa azione modifica un altro amministratore. Inserisci la tua password e un codice della tua app di autenticazione (o un codice di recupero) per confermare che sei tu.',
            ownPassword: 'La tua password',
            ownCode: 'Il tuo codice',
            mfaResetDone: 'Due passaggi reimpostati',
            bulkDeleteTitle_one: 'Eliminare {{count}} utente?',
            bulkDeleteTitle_other: 'Eliminare {{count}} utenti?',
            bulkDisableTitle_one: 'Disattivare {{count}} utente?',
            bulkDisableTitle_other: 'Disattivare {{count}} utenti?',
            bulkDeleteDescription:
                "Perdono subito l'accesso e gli account non possono essere ripristinati. I diagrammi che hanno creato restano nei loro progetti e diventano tuoi.",
            bulkDisableDescription:
                "Sono disconnessi subito e non possono accedere finché non li riattivi. I loro diagrammi e l'accesso ai progetti restano invariati.",
            bulkDeleteAction_one: 'Elimina {{count}} utente',
            bulkDeleteAction_other: 'Elimina {{count}} utenti',
            bulkDisableAction_one: 'Disattiva {{count}} utente',
            bulkDisableAction_other: 'Disattiva {{count}} utenti',
        },
    },
    database: {
        connections: {
            title: 'Connessioni al database',
            titleNew: 'Nuova connessione',
            titleEdit: 'Modifica connessione',
            descriptionList:
                'Salvate per {{project}}. I suoi editor le usano per importare, risincronizzare e controllare il drift. Le password sono memorizzate cifrate e non vengono più mostrate.',
            descriptionForm:
                'Si connette in sola lettura per leggere lo schema.',
            noStore:
                'Questo server non può ancora memorizzare le password, quindi nessuna connessione può essere salvata. Chi lo gestisce deve impostare <code>CONNECTION_KEY</code> (almeno 32 caratteri) e riavviarlo.',
            loading: 'Caricamento…',
            empty: 'Ancora nessuna connessione.',
            listLabel: 'Connessioni',
            editAria: 'Modifica {{name}}',
            deleteAria: 'Elimina {{name}}',
            add: 'Aggiungi connessione',
            namePlaceholder: 'Nome, es. Replica di produzione',
            nameLabel: 'Nome',
            dialectLabel: 'Tipo di database',
            host: 'Host',
            port: 'Porta',
            database: 'Database',
            user: 'Utente',
            password: 'Password',
            passwordMoves:
                'Password (obbligatoria per cambiare host, porta o tipo)',
            passwordKeep:
                'Password (lascia vuoto per mantenere quella salvata)',
            ssl: 'Usa SSL / TLS',
            sslOff: 'SSL / TLS è disattivato: la password e lo schema viaggiano non cifrati. Usalo solo su una rete fidata.',
            trustCertificate: 'Considera attendibile il certificato del server',
            testNeedsPassword: 'Digita la password per testare la connessione',
            test: 'Testa connessione',
            back: 'Indietro',
            working: 'In corso…',
            save: 'Salva',
            tested_one: 'Connesso a {{database}}. Trovato {{count}} schema.',
            tested_other: 'Connesso a {{database}}. Trovati {{count}} schemi.',
            deleteTitle: 'Eliminare questa connessione?',
            deleteBody:
                '"{{name}}" viene rimossa per tutti in {{project}}. Tutto ciò che la usa, come un controllo del drift, richiede un\'altra connessione.',
            cancel: 'Annulla',
            delete: 'Elimina',
        },
        importFromDb: {
            badMetadata:
                'Il server ha restituito metadati in un formato imprevisto.',
            title: 'Importa dal database',
            descriptionConnect:
                'Connettiti in sola lettura per leggere lo schema. Le credenziali sono usate solo per questa richiesta, a meno che tu non salvi la connessione.',
            descriptionSelect: 'Scegli gli schemi e le tabelle da importare.',
            descriptionPreview: 'Controlla cosa verrà creato.',
            savedConnection: 'Connessione salvata',
            newConnection: 'Nuova connessione',
            dialectLabel: 'Tipo di database',
            host: 'Host',
            port: 'Porta',
            database: 'Database',
            user: 'Utente',
            password: 'Password',
            passwordSaved: 'Password (lascia vuoto per usare quella salvata)',
            ssl: 'Usa SSL / TLS',
            sslOff: 'SSL / TLS è disattivato: la password e lo schema viaggiano non cifrati. Usalo solo su una rete fidata.',
            trustCertificate: 'Considera attendibile il certificato del server',
            saveAsPlaceholder: 'Salva questa connessione come… (facoltativo)',
            saveAsLabel: 'Salva connessione come',
            connect: 'Connetti',
            connecting: 'Connessione…',
            noTables: 'Nessuna tabella trovata in questo database.',
            showMore: 'Mostra altre ({{remaining}} rimaste)',
            schemaAria: 'Schema {{schema}}',
            viewSuffix: ' (vista)',
            back: 'Indietro',
            next: 'Avanti',
            diagramName: 'Nome del diagramma',
            tables_one: '{{count}} tabella',
            tables_other: '{{count}} tabelle',
            views_one: ' e {{count}} vista',
            views_other: ' e {{count}} viste',
            schemas_one: '{{count}} schema',
            schemas_other: '{{count}} schemi',
            summary:
                '{{tables}}{{views}} da {{schemas}} ({{list}}). Vengono importate anche le relazioni tra le tabelle selezionate.',
            create: 'Crea diagramma',
            creating: 'Creazione…',
        },
        changes: {
            none: 'nessuno',
            groupTables: 'Tabelle',
            groupColumns: 'Colonne',
            groupIndexes: 'Indici',
            groupRelationships: 'Relazioni',
            addTable: 'Aggiungi la tabella {{key}}',
            addView: 'Aggiungi la vista {{key}}',
            removeTable: 'Rimuovi la tabella {{key}}',
            removeView: 'Rimuovi la vista {{key}}',
            tableComment: 'Cambia la descrizione di {{table}}',
            columnAdded: 'Aggiungi la colonna {{table}}.{{column}} ({{type}})',
            columnRemoved: 'Rimuovi la colonna {{table}}.{{column}}',
            columnChanged:
                'Cambia la colonna {{table}}.{{column}}: {{changes}}',
            indexAdded: "Aggiungi l'indice {{name}} su {{table}} ({{columns}})",
            indexAddedUnique:
                "Aggiungi l'indice univoco {{name}} su {{table}} ({{columns}})",
            indexRemoved:
                "Rimuovi l'indice {{name}} su {{table}} ({{columns}})",
            indexRemovedUnique:
                "Rimuovi l'indice univoco {{name}} su {{table}} ({{columns}})",
            relationshipAdded:
                'Aggiungi la relazione {{name}}: {{from}}({{fromColumns}}) → {{to}}({{toColumns}})',
            relationshipRemoved:
                'Rimuovi la relazione {{name}}: {{from}}({{fromColumns}}) → {{to}}({{toColumns}})',
            relationshipChanged:
                'Cambia la relazione {{name}}: ora {{from}}({{fromColumns}}) → {{to}}({{toColumns}})',
            renameHint: '{{from}} potrebbe essere stato rinominato in {{to}}',
            renameTable:
                'Rinomina la tabella {{from}} → {{to}} (mantiene posizione, colore e relazioni)',
            renameColumn: 'Rinomina la colonna {{table}}.{{from}} → {{to}}',
            fieldType: 'tipo {{from}} → {{to}}',
            nullable: 'ora nullable',
            notNull: 'ora NOT NULL',
            primaryKey: 'ora chiave primaria',
            notPrimaryKey: 'non più chiave primaria',
            unique: 'ora univoco',
            notUnique: 'non più univoco',
            autoIncrement: 'ora auto-incremento',
            notAutoIncrement: 'non più auto-incremento',
            fieldDefault: 'predefinito {{from}} → {{to}}',
            fieldLength: 'lunghezza {{from}} → {{to}}',
            fieldPrecision: 'precisione {{from}} → {{to}}',
            fieldScale: 'scala {{from}} → {{to}}',
            fieldComment: 'descrizione cambiata',
        },
        resync: {
            title: 'Risincronizza dal database',
            description:
                'Preleva le modifiche dal database attivo. Layout, colori, aree, note e descrizioni vengono mantenuti.',
            noSource:
                "Questo diagramma non è stato importato da un database in questo browser, quindi non c'è un'origine da cui risincronizzare. Usa Importa dal database per crearne una.",
            lastSynced: 'Ultima sincronizzazione {{date}}.',
            passwordLabel: 'Password del database',
            passwordRequired:
                'Inserisci la password del database per continuare.',
            checking: 'Controllo…',
            check: 'Controlla le modifiche',
            clean: 'Nessuna modifica. Il diagramma corrisponde al database.',
            possibleRenames: 'Possibili rinominazioni',
            back: 'Indietro',
            applying: 'Applicazione…',
            apply: 'Applica {{n}} selezionate',
            applied: 'Applicate {{n}} modifiche',
            serverNotUpdated:
                'Applicato qui, ma la copia sul server non è aggiornata',
        },
        drift: {
            badgeFailed: 'Controllo non riuscito',
            badge: 'Drift: {{total}}',
            severity: {
                breaking: 'Critico',
                warning: 'Avviso',
                info: 'Info',
            },
            control: 'Drift',
            title: 'Drift del database',
            description:
                'Confronta questo diagramma con il database attivo e ti dice dove non corrispondono più.',
            notOnServer:
                'Questo diagramma non è ancora sul server. Viene caricato automaticamente quando salvi le impostazioni.',
            nothing: 'Nulla.',
            savedConnection: 'Connessione salvata',
            chooseConnection: 'Scegli una connessione salvata',
            addConnection: 'Aggiungi una connessione',
            manageConnections: 'Gestisci connessioni',
            noConnections:
                'In questo progetto non ci sono ancora connessioni salvate. Aggiungi il database descritto da questo diagramma per confrontarlo.',
            webhookLabel: 'URL del webhook',
            webhookPlaceholder:
                'URL del webhook (facoltativo): riceve un POST JSON quando viene rilevato un drift',
            webhookSaved:
                'Webhook salvato per {{host}}: digita un nuovo URL per sostituirlo',
            removeWebhook: 'Rimuovi webhook',
            webhookRemoved:
                'Il webhook salvato viene rimosso la prossima volta che premi Controlla ora',
            working: 'In corso…',
            checkNow: 'Controlla ora',
            lastCheck: 'Ultimo controllo {{date}}:',
            statusClean: 'nessun drift',
            statusError: 'controllo non riuscito',
            statusDrifted: '{{n}} differenze',
            webhookSuffix: ' · webhook {{url}}',
            onlyInDatabase: 'Solo nel database',
            onlyInDiagram: 'Solo nel diagramma',
            differs: 'Le definizioni differiscono',
            hint: 'Suggerimento: {{hint}}',
            notImported:
                'Questo diagramma non è stato importato da un database in questo browser',
            update: 'Aggiorna il diagramma dal database',
            dismissed: 'Ignorato',
            dismiss: 'Ignora',
            noCheckYet:
                'Nessun controllo è stato ancora eseguito. Scegli una connessione e premi Controlla ora.',
            thisProject: 'questo progetto',
        },
        getLatest: {
            failedTitle: "Impossibile ottenere l'ultima versione",
            title: "Ottenere l'ultima versione?",
            description:
                '"{{name}}" viene sostituito dalla versione salvata nel progetto. Le modifiche non salvate nel progetto andranno perse.',
            cancel: 'Annulla',
            confirm: "Ottieni l'ultima",
            aria: "Ottieni l'ultima versione dal server",
        },
        lint: {
            button: 'Lint',
            panel: 'Lint',
            heading:
                'Lint dello schema ({{errors}} errori, {{warnings}} avvisi, {{info}} info)',
            settings: 'Impostazioni lint',
            close: 'Chiudi lint',
            clean: 'Nessun problema trovato.',
            severityTitle: {
                error: 'Errori',
                warning: 'Avvisi',
                info: 'Info',
            },
            showOnCanvas: "Mostra sull'area di lavoro",
            fix: 'Correggi',
            fixStaleTitle: 'Questa correzione non è più applicabile',
            fixStaleBody:
                'Il diagramma è cambiato da quando è stato eseguito il controllo.',
            fixApplied: 'Correzione applicata',
            saveFailedTitle:
                'Le impostazioni lint non sono state salvate sul server',
            saveFailedBody: 'Sono tornate le impostazioni precedenti. Riprova.',
        },
        lintText: {
            messages: {
                noPrimaryKey:
                    'La tabella {{table}} non ha una chiave primaria.',
                orphanTable: 'La tabella {{table}} non ha relazioni.',
                noDescription: 'La tabella {{table}} non ha una descrizione.',
                reservedTable:
                    'Il nome di tabella “{{table}}” è una parola riservata.',
                reservedColumn:
                    'La colonna “{{table}}.{{column}}” è una parola riservata.',
                varcharNoLength:
                    'La colonna {{table}}.{{column}} è {{type}} senza lunghezza.',
                nullableInUniqueIndex:
                    'La colonna {{table}}.{{column}} è nullable ma fa parte dell’indice univoco {{index}}.',
                nullableUnique:
                    'La colonna {{table}}.{{column}} è nullable ma univoca.',
                indexRepeatsPk:
                    'L’indice {{index}} su {{table}} ripete la chiave primaria.',
                indexDuplicate:
                    'L’indice {{index}} su {{table}} duplica {{other}}.',
                indexCovered:
                    'L’indice {{index}} su {{table}} è già coperto da {{other}}.',
                indexCoveredByPk:
                    'L’indice {{index}} su {{table}} è già coperto dalla chiave primaria.',
                fkTypeMismatch:
                    '{{from}}.{{column}} è {{type}} ma fa riferimento a {{to}}.{{toColumn}} che è {{toType}}.',
                fkNoIndex:
                    'La chiave esterna {{from}}({{columns}}) → {{to}} non ha un indice.',
                tableCase: 'La tabella “{{name}}” non è in {{style}}.',
                columnCase:
                    'La colonna “{{table}}.{{name}}” non è in {{style}}.',
                tableSingular:
                    'La tabella “{{table}}” è al singolare, ma la maggior parte delle tabelle è al plurale.',
                tablePlural:
                    'La tabella “{{table}}” è al plurale, ma la maggior parte delle tabelle è al singolare.',
            },
            rules: {
                'table-without-primary-key': {
                    title: 'Tabella senza chiave primaria',
                    description:
                        'Ogni tabella dovrebbe avere una chiave primaria.',
                },
                'foreign-key-without-index': {
                    title: 'Chiave esterna senza indice',
                    description:
                        'I join e le eliminazioni sulla tabella padre sono lenti senza un indice sulla colonna della chiave esterna.',
                },
                'foreign-key-type-mismatch': {
                    title: 'Tipo della chiave esterna diverso dalla colonna referenziata',
                    description:
                        'Le due colonne di una relazione dovrebbero avere lo stesso tipo.',
                },
                'nullable-in-unique-key': {
                    title: 'Colonna nullable in una chiave univoca',
                    description:
                        'La maggior parte dei database consente molti NULL in una chiave univoca, che quindi non impone ciò che sembra imporre.',
                },
                'duplicate-index': {
                    title: 'Indice duplicato',
                    description:
                        'Due indici sulle stesse colonne, o un indice che ripete la chiave primaria.',
                },
                'overlapping-index': {
                    title: 'Indice sovrapposto',
                    description:
                        'Un indice che è solo l’inizio di un altro indice aumenta il costo di scrittura senza alcun vantaggio.',
                },
                'naming-case': {
                    title: 'Stile dei nomi incoerente',
                    description: 'Mescolanza di snake_case e camelCase.',
                },
                'naming-plural': {
                    title: 'Numero incoerente nei nomi delle tabelle',
                    description:
                        'Mescolanza di nomi di tabella al singolare e al plurale.',
                },
                'reserved-word': {
                    title: 'Parola riservata come nome',
                    description:
                        'I nomi che sono parole riservate SQL vanno sempre racchiusi tra virgolette.',
                },
                'orphan-table': {
                    title: 'Tabella senza relazioni',
                    description:
                        'Una tabella che nessuno referenzia e che non referenzia nulla.',
                },
                'missing-table-description': {
                    title: 'Tabella senza descrizione',
                    description: 'Documentate a cosa serve ogni tabella.',
                },
                'varchar-without-length': {
                    title: 'varchar senza lunghezza',
                    description:
                        'In SQL Server un varchar semplice è lungo un carattere; MySQL e MariaDB lo rifiutano.',
                },
            },
        },
        lintSettings: {
            title: 'Impostazioni lint',
            description:
                'Scegli quali regole vengono eseguite per questo diagramma e quanto è grave ciascuna.',
            rules: 'Regole',
            enabledCount: '{{enabled}} di {{total}} attive',
            enableRule: 'Attiva {{title}}',
            severityFor: 'Gravità per {{title}}',
            severity: {
                error: 'Errore',
                warning: 'Avviso',
                info: 'Info',
            },
            naming: 'Nomi',
            nameStyle: 'Stile dei nomi',
            styleAuto: 'Rileva dal diagramma',
            tableNames: 'Nomi delle tabelle',
            tablesConsistent: 'Coerenti',
            tablesPlural: 'Plurale',
            tablesSingular: 'Singolare',
            tablesAny: 'Non controllare',
            reset: 'Ripristina i valori predefiniti',
            cancel: 'Annulla',
            save: 'Salva',
        },
    },
    workspace: {
        lockedReason: {
            takenSelf:
                "Questo diagramma è aperto in modifica in un'altra scheda o finestra, quindi qui è in sola lettura.",
            takenOther:
                '{{holder}} sta modificando questo diagramma, quindi per ora è in sola lettura per te.',
            someoneElse: 'Qualcun altro',
            unbound:
                'Questo diagramma non è in un progetto, quindi è in sola lettura. Spostalo in un progetto per modificarlo.',
            lost: 'Non hai più accesso a questo diagramma sul server, quindi è in sola lettura.',
            viewerProject:
                'Hai accesso in sola visualizzazione a {{project}}. Chiedi a un amministratore il ruolo di Editor per apportare modifiche.',
            viewerThis:
                'Hai accesso in sola visualizzazione a questo progetto. Chiedi a un amministratore il ruolo di Editor per apportare modifiche.',
            error: 'Impossibile raggiungere il server, quindi per ora questo diagramma è in sola lettura.',
        },
        publishStatus: {
            notSynced: 'Non sincronizzato con il server',
            notPublished: 'Non pubblicato',
            published: 'Pubblicato v{{version}}',
            publishedChanges:
                'Pubblicato v{{version}}, modifiche non pubblicate',
        },
        shareLinks: {
            access: {
                anyone: 'Chiunque abbia il link',
                signed_in: 'Solo utenti connessi',
                off: 'Disattivato',
            },
            status: {
                active: 'Attivo',
                off: 'Disattivato',
                expired: 'Scaduto',
                revoked: 'Revocato',
            },
            expiry: {
                revoked: 'Revocato {{when}}',
                never: 'Non scade mai',
                expired: 'Scaduto {{when}}',
                expires: 'Scade {{when}}',
            },
        },
        viewer: {
            unnamedTable: 'senza nome',
        },
        lastSaved: 'Salvato {{when}}',
        diagramSummary: {
            table_one: '{{count}} tabella',
            table_other: '{{count}} tabelle',
            relationship_one: '{{count}} relazione',
            relationship_other: '{{count}} relazioni',
        },
        accessBanner: {
            moveAria: 'Progetto in cui spostare questo diagramma',
            choosePlaceholder: 'Scegli un progetto…',
            move: 'Sposta nel progetto',
            askAdmin:
                'Chiedi a un amministratore di aggiungerti a un progetto.',
            retry: 'Riprova',
            takenHint:
                'Deve uscire dal diagramma prima che tu possa continuare a lavorare.',
            takenSelfHint:
                "Chiudi l'altra scheda o finestra per continuare a lavorare qui.",
            poke: 'Sollecita',
            poking: 'Invio…',
            pokeWaiting: 'In attesa di risposta…',
            pokeLoading: 'Caricamento…',
            pokeAgainIn: 'Sollecita di nuovo tra {{time}}',
            pokeHint: 'Chiedi a {{holder}} di uscire da questo diagramma',
            pokeSent:
                'Richiesta inviata. In attesa della risposta di {{holder}}… ({{seconds}} s)',
            pokeDeclined: 'La tua richiesta è stata rifiutata; riprova.',
            pokeUnanswered: '{{holder}} non ha risposto. Riprova.',
            pokeAccepted:
                "{{holder}} ha lasciato il diagramma. Caricamento dell'ultima versione…",
        },
        poke: {
            request: {
                title: '{{requester}} vuole modificare questo diagramma',
                description:
                    "Ti è stato chiesto di uscire. Se accetti, le tue ultime modifiche vengono salvate prima e il diagramma diventa di sola lettura per te. Se rifiuti, l'altra persona viene avvisata e puoi continuare a lavorare.",
                decline: 'Rifiuta',
                agree: 'Accetta ed esci',
                saving: 'Salvataggio…',
                failedTitle: 'Impossibile rispondere alla richiesta',
                saveFailedTitle: 'Le tue modifiche non sono state salvate',
                saveFailed:
                    'Sei ancora tu a modificare questo diagramma. Riprova oppure rifiuta la richiesta.',
            },
        },
        diagramAccess: {
            backToProjects: 'Torna ai progetti',
            projectNotFound: 'Progetto non trovato',
            projectNotFoundDetail: 'Non esiste, oppure non sei stato aggiunto.',
            diagramNotFound: 'Diagramma non trovato',
            diagramNotFoundDetail:
                'Non è in questo progetto, oppure non hai accesso.',
            openFailed: 'Impossibile aprire questo diagramma',
            retry: 'Riprova',
            unpublished:
                'Questo diagramma non è ancora stato pubblicato. Chiedi a un editor di pubblicarlo.',
        },
        newDiagram: {
            defaultName: 'Diagramma senza titolo',
            title: 'Nuovo diagramma',
            description:
                'Verrà creato in {{project}} e tutti gli assegnati potranno aprirlo.',
            nameLabel: 'Nome del diagramma',
            databaseType: 'Tipo di database',
            creating: 'Creazione…',
            create: 'Crea diagramma',
            import: 'Importa dal database…',
        },
        projectDiagrams: {
            empty: 'Ancora nessun diagramma in questo progetto.',
            table: 'Diagrammi',
            name: 'Nome',
            createdBy: 'Creato da',
            created: 'Creato',
            lastModified: 'Ultima modifica',
            tables: 'Tabelle',
            role: {
                owner: 'Admin',
                editor: 'Editor',
                viewer: 'Visualizzatore',
            },
            savedHere: 'Salvato in questo browser',
            counts: '{{tables}}, {{relationships}}',
            actionsFor: 'Azioni per {{title}}',
            open: 'Apri',
            getLatestFromServer: "Ottieni l'ultima dal server",
            deleteForEveryone: 'Elimina per tutti',
            deleteTitle: 'Eliminare questo diagramma?',
            discardTitle: 'Scartare la tua copia locale?',
            deleteDescription:
                '"{{title}}" sarà eliminato per tutti nel progetto. L\'operazione non può essere annullata.',
            discardDescription:
                'Le modifiche a "{{title}}" non salvate nel progetto andranno perse e verrà scaricata l\'ultima versione.',
            cancel: 'Annulla',
            getLatest: "Ottieni l'ultima",
        },
        projectOpen: {
            descriptionEdit:
                'Apri un diagramma di questo progetto, oppure creane uno nuovo.',
            descriptionView: 'Apri un diagramma di questo progetto.',
            searchPlaceholder: 'Cerca diagrammi…',
            searchLabel: 'Cerca diagrammi',
            noMatch: 'Nessun diagramma corrisponde a “{{query}}”.',
            cancel: 'Annulla',
            newDiagram: 'Nuovo diagramma',
            openDiagram: 'Apri diagramma',
        },
        publish: {
            published: 'Pubblicato v{{version}}',
            failed: 'Pubblicazione non riuscita',
            settingFailed: "Impossibile cambiare l'impostazione",
            buttonAria: 'Pubblica. {{status}}',
            button: 'Pubblica',
            title: 'Pubblica diagramma',
            description:
                '{{status}}. I visualizzatori vedono solo le versioni pubblicate.',
            note: 'Nota (facoltativa)',
            autoPublish: 'Pubblica automaticamente a ogni salvataggio',
        },
        listError: {
            retry: 'Riprova',
        },
        autosave: {
            conflict: 'Qualcun altro ha salvato una versione più recente',
            overwriteTitle: 'Sovrascrivere la versione salvata?',
            overwriteBody:
                'La tua versione sostituisce quella più recente salvata da un altro. Le sue modifiche andranno perse.',
            overwriteCancel: 'Annulla',
            overwrite: 'Sovrascrivi con la mia',
            notSaved: 'Non salvato',
            otherTab:
                'Questo diagramma è stato modificato in un altro tab. Ricarica la pagina per vedere le modifiche; salvare qui le sostituirà.',
            volatile:
                "Questo browser blocca l'archiviazione, quindi le modifiche non vengono salvate. Esporta il diagramma prima di andare via.",
            storageFailed:
                'Non è stato possibile preparare il database del browser, quindi i diagrammi salvati non possono ancora essere mostrati. Non è stato eliminato nulla.',
            storageRetry: 'Riprova',
            loadFailed:
                'Impossibile caricare questo diagramma. È ancora salvato; il problema potrebbe essere temporaneo.',
            loadRetry: 'Riprova',
            notSavedRetry: 'Non salvato. Clicca per riprovare',
            unsaved: 'Modifiche non salvate',
            unsavedRetry: 'Modifiche non salvate. Clicca per salvare ora',
            saving: 'Salvataggio…',
            saved: 'Salvato nel progetto',
        },
        share: {
            accessAnyone: 'Chiunque abbia il link',
            accessSignedIn: 'Utenti connessi',
            accessOff: 'Disattivato',
            copyFailed:
                'Copia non riuscita. Seleziona il link e copialo manualmente.',
            title: 'Condividi',
            description:
                "I link in sola lettura mostrano l'ultima versione pubblicata. Pubblica per aggiornare ciò che vedono i visualizzatori.",
            urlLabel: 'URL di condivisione',
            copied: 'Copiato',
            copy: 'Copia link',
            urlHidden:
                "L'URL di questo link non può essere mostrato di nuovo. Rigeneralo per ottenerne uno nuovo.",
            access: 'Accesso',
            accessAria: 'Chi può aprire questo link',
            expires: 'Scade',
            live: 'Aggiornamenti in tempo reale',
            confirmRegenerate: 'Sì, rigenera',
            keepLink: 'Mantieni',
            regenerateWarning:
                "L'URL attuale smette di funzionare per tutti coloro che ce l'hanno.",
            regenerate: 'Rigenera',
            create: 'Crea link',
        },
        shareList: {
            loading: 'Caricamento…',
            empty: 'Questo diagramma non ha link di condivisione.',
            label: 'Link di condivisione',
            live: 'Tempo reale',
            made: 'Creato',
            madeBy: 'Creato da',
            madeByDeleted: 'Creato da un utente eliminato',
            confirmRevoke: 'Sì, revoca',
            keep: 'Mantieni',
            revoke: 'Revoca',
            revokeWarning:
                "Chiunque usi questo link perde subito l'accesso, comprese le persone che lo guardano in tempo reale. L'operazione non può essere annullata.",
        },
        viewerPage: {
            brand: 'QBase',
            pageTitle: 'QBase - Diagramma condiviso',
            titleNamed: 'QBase - {{name}}',
            loading: 'Caricamento…',
            notPublishedTitle: 'Non ancora pubblicato',
            notPublishedDetail:
                'Il link funziona, ma il proprietario non ha ancora pubblicato questo diagramma. Riprova più tardi.',
            notFoundTitle: 'Link non disponibile',
            notFoundDetail:
                'Questo link non esiste, è scaduto oppure è stato revocato.',
            loginTitle: 'Accedi per visualizzare',
            loginDetail:
                'Il proprietario ha limitato questo diagramma agli utenti connessi.',
            signIn: 'Accedi',
            error: 'Impossibile caricare questo diagramma.',
            retry: 'Riprova',
            status: 'v{{version}} · sola lettura',
            statusLive: 'v{{version}} · tempo reale · sola lettura',
            search: 'Cerca tabelle e campi',
        },
        viewerNode: {
            view: 'vista',
            fieldCount_one: '{{count}} campo',
            fieldCount_other: '{{count}} campi',
            unique: 'Univoco',
            uniqueShort: 'UQ',
            notNull: 'Non nullo',
            noFields: 'Nessun campo',
        },
    },
};
