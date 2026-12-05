// German text for the Qubdi (server) screens.
export const de = {
    account: {
        errors: {
            invalid_credentials: 'E-Mail oder Passwort ist falsch.',
            email_taken: 'Diese E-Mail-Adresse ist bereits registriert.',
            signup_disabled:
                'Konten werden von einem Admin angelegt. Bitten Sie ihn um Zugang.',
            step_up_required:
                'Geben Sie zum Fortfahren Ihr eigenes Passwort ein: Dies ändert einen anderen Administrator.',
            invalid_setup_token:
                'Dieses Einrichtungstoken ist nicht korrekt. Verwenden Sie das auf dem Server gesetzte SETUP_TOKEN.',
            setup_token_required:
                'Auf dem Server ist kein SETUP_TOKEN gesetzt: Setzen Sie eines (mindestens 16 Zeichen) und starten Sie neu, bevor Sie das erste Konto anlegen.',
            invalid_request: 'Bitte prüfen Sie Ihre Eingaben.',
            wrong_password: 'Das aktuelle Passwort ist falsch.',
            invalid_code:
                'Dieser Code ist nicht korrekt. Prüfen Sie die App und versuchen Sie es erneut.',
            managed_by_qauth:
                'Konten und Passwörter werden in QAuth verwaltet. Wenden Sie sich an Ihren QAuth-Administrator.',
            qauth_forbidden:
                'Sie sind in QAuth kein Administrator dieser App und können hier keine Personen anlegen. Wenden Sie sich an Ihren QAuth-Administrator.',
            auth_unavailable:
                'Die Anmeldung ist gerade nicht möglich: QAuth ist nicht erreichbar. Versuchen Sie es gleich noch einmal.',
            account_exists:
                'Hier gibt es bereits ein Konto mit dieser Adresse. Bitten Sie einen Administrator, es zu verknüpfen.',
            invalid_challenge:
                'Die Anmeldung hat zu lange gedauert oder es wurden zu viele falsche Codes eingegeben. Geben Sie Ihr Passwort erneut ein.',
            mfa_code_required:
                'Geben Sie den Code aus Ihrer Authenticator-App (oder einen Wiederherstellungscode) ein.',
            mfa_unavailable:
                'Die Zwei-Faktor-Anmeldung kann auf diesem Server derzeit nicht verwendet werden (der Verschlüsselungsschlüssel fehlt).',
            already_enabled: 'Die Zwei-Faktor-Anmeldung ist bereits aktiv.',
            not_enabled: 'Die Zwei-Faktor-Anmeldung ist nicht aktiv.',
            setup_first: 'Starten Sie zuerst die Einrichtung.',
            cannot_reset_self:
                'Deaktivieren Sie Ihre eigene Zwei-Faktor-Anmeldung über das Kontomenü.',
            weak_password: 'Dieses Passwort erfüllt die Regeln unten nicht.',
            same_password:
                'Wählen Sie ein Passwort, das sich vom aktuellen unterscheidet.',
            password_change_required:
                'Wählen Sie Ihr eigenes Passwort, bevor Sie fortfahren.',
            forbidden: 'Dazu fehlt Ihnen die Berechtigung.',
            not_found: 'Nicht gefunden.',
            encryption_not_configured:
                'Dieser Server kann keine Passwörter speichern (CONNECTION_KEY ist nicht gesetzt).',
            name_taken: 'Dieser Name wird bereits verwendet.',
            password_required:
                'Geben Sie das Passwort erneut ein, um Host, Port oder Typ einer gespeicherten Verbindung zu ändern.',
            too_many_attempts:
                'Zu viele fehlgeschlagene Versuche. Warten Sie einige Minuten und versuchen Sie es erneut.',
            invalid_webhook: 'Diese Webhook-URL ist ungültig.',
            connection_required:
                'Wählen Sie zuerst eine gespeicherte Verbindung.',
            connection_not_found:
                'Diese gespeicherte Verbindung existiert nicht.',
            not_configured:
                'Speichern Sie zuerst die Abweichungseinstellungen.',
            already_running: 'Eine Prüfung läuft bereits.',
            no_project:
                'Öffnen Sie dieses Diagramm aus einem Projekt, bevor Sie es auf dem Server speichern.',
            last_admin:
                'Es muss mindestens einen Admin geben, der sich anmelden kann.',
            cannot_disable_self:
                'Sie können Ihr eigenes Konto nicht deaktivieren.',
            cannot_sign_out_self:
                'Sie können sich hier nicht selbst abmelden. Verwenden Sie Abmelden im Kontomenü.',
            invalid_name:
                'Verwenden Sie Buchstaben oder Ziffern im Projektnamen; er wird zur Webadresse.',
            reserved_name:
                'Dieser Name wird von der App selbst verwendet. Wählen Sie einen anderen.',
            cannot_delete_self: 'Sie können Ihr eigenes Konto nicht löschen.',
            invalid_response:
                'Der Server hat eine Antwort gesendet, die diese App nicht lesen kann.',
            requestFailed: 'Anfrage fehlgeschlagen ({{code}}).',
            locked: 'Jemand anderes bearbeitet dieses Diagramm.',
            lockedBy: '{{holder}} bearbeitet dieses Diagramm.',
            poke_cooldown:
                'Sie haben gerade erst gefragt. Warten Sie einige Minuten, bevor Sie erneut fragen.',
            poke_pending:
                'Jemand hat die bearbeitende Person bereits gebeten, das Diagramm zu verlassen. Warten Sie auf die Antwort und versuchen Sie es dann erneut.',
            poke_expired: 'Für diese Anfrage ist die Zeit abgelaufen.',
            poke_answered: 'Diese Anfrage wurde bereits beantwortet.',
            lock_changed:
                'Dieses Diagramm wird nicht mehr von dieser Seite aus bearbeitet.',
            lock_busy:
                'Dieses Diagramm wechselt gerade den Bearbeiter. Versuchen Sie es gleich noch einmal.',
            target_blocked:
                'Diese Datenbankadresse ist nicht erlaubt. Bitten Sie einen Admin, ihren Host freizugeben.',
            privileged_login:
                'Dieses SQL-Server-Login ist ein sysadmin oder db_owner. Verwenden Sie ein Login, das nur das Schema lesen kann.',
            connection_failed:
                'Die Verbindung zur Datenbank ist fehlgeschlagen. Prüfen Sie Adresse, Port, Name und Zugangsdaten.',
            unreachable: 'Der Server ist nicht erreichbar.',
            invalidDiagram:
                'Die Serverkopie dieses Diagramms konnte nicht gelesen werden.',
        },
        authDialog: {
            twoFactorTitle: 'Zwei-Faktor-Authentifizierung',
            recoveryDescription:
                'Geben Sie einen Ihrer Wiederherstellungscodes ein. Jeder funktioniert nur einmal.',
            codeDescription:
                'Geben Sie den 6-stelligen Code ein, den Ihre Authenticator-App für QBase anzeigt.',
            verify: 'Bestätigen',
            useAuthenticator: 'Stattdessen die Authenticator-App verwenden',
            useRecovery: 'Stattdessen einen Wiederherstellungscode verwenden',
            back: 'Zurück',
            signIn: 'Anmelden',
            createAdmin: 'Admin-Konto erstellen',
            signInDescription:
                'Melden Sie sich an, um Diagramme mit Ihrem QBase-Server zu synchronisieren. Konten werden von einem Admin angelegt.',
            setupDescription:
                'Dieser Server hat noch keine Benutzer. Das erste Konto wird zum Admin und kann alle anderen anlegen.',
            email: 'E-Mail',
            password: 'Passwort',
            setupToken: 'Einrichtungstoken',
            setupTokenHint:
                'Es ist das SETUP_TOKEN, das der Serveradministrator gesetzt hat.',
        },
        accountMenu: {
            signIn: 'Anmelden',
            admin: 'Admin',
            adminSuffix: ' (Admin)',
            thisProject: 'dieses Projekt',
            projects: 'Projekte',
            databaseConnections: 'Datenbankverbindungen',
            resync: 'Erneut aus Datenbank synchronisieren',
            share: 'Teilen',
            members: 'Mitglieder',
            adminPanel: 'Admin-Bereich',
            changePassword: 'Passwort ändern',
            twoFactor: 'Zwei-Faktor-Authentifizierung',
            signOut: 'Abmelden',
            signOutFailed:
                'Abmelden war nicht möglich. Prüfen Sie Ihre Verbindung und versuchen Sie es erneut.',
            signOutUnsavedTitle: 'Mit ungespeicherten Änderungen abmelden?',
            signOutUnsaved:
                'Einige Änderungen konnten nicht auf dem Server gespeichert werden. Beim Abmelden wird die in diesem Browser gespeicherte Kopie gelöscht, die Änderungen gehen also verloren. Trotzdem abmelden?',
            signOutAnyway: 'Trotzdem abmelden',
            signOutStay: 'Angemeldet bleiben',
        },
        changePassword: {
            forcedTitle: 'Eigenes Passwort wählen',
            title: 'Passwort ändern',
            forcedDescription:
                'Ein Admin hat für Ihr Konto ein temporäres Passwort festgelegt. Geben Sie es als aktuelles Passwort ein und wählen Sie dann eines, das nur Sie kennen.',
            description:
                'Geben Sie Ihr aktuelles Passwort ein und wählen Sie ein neues.',
            currentPassword: 'Aktuelles Passwort',
            newPassword: 'Neues Passwort',
            factor: 'Authenticator- oder Wiederherstellungscode',
            done: 'Passwort geändert. Andere Geräte wurden abgemeldet.',
            refreshFailed:
                'Ihr Passwort wurde geändert, aber diese Seite konnte nicht aktualisiert werden. Laden Sie die Seite neu, um fortzufahren.',
            submit: 'Passwort ändern',
            signOut: 'Abmelden',
        },
        codeField: {
            recoveryLabel: 'Wiederherstellungscode',
            authenticatorLabel: 'Authenticator-Code',
            recoveryPlaceholder: 'Wiederherstellungscode',
            digitsPlaceholder: '6-stelliger Code',
        },
        passwordField: {
            show: 'Passwort anzeigen',
            placeholder: 'Passwort',
            rules: 'Passwortregeln',
            met: ' (erfüllt)',
            notMet: ' (nicht erfüllt)',
            rule: {
                min_length: 'Mindestens {{length}} Zeichen',
                uppercase: 'Ein Großbuchstabe',
                number: 'Eine Ziffer',
                symbol: 'Ein Sonderzeichen, z. B. ! oder #',
                email: 'Nicht Ihre E-Mail-Adresse',
            },
        },
        signInPrompt: {
            needsSetup:
                'Dieser Server hat noch keine Benutzer. Erstellen Sie das Admin-Konto, um zu beginnen.',
            signInSee:
                'Melden Sie sich an, um Ihre Projekte zu sehen. Konten werden von einem Admin angelegt.',
            signInOpen:
                'Melden Sie sich an, um Ihre Projekte zu öffnen. Konten werden von einem Admin angelegt.',
            createAdmin: 'Admin-Konto erstellen',
            signIn: 'Anmelden',
        },
        sessionEnded:
            'Sie wurden abgemeldet. Ein Konto kann nur einmal gleichzeitig angemeldet sein, es wurde also möglicherweise auf einem anderen Gerät oder in einem anderen Browser angemeldet.',
        poweredBy: 'Bereitgestellt von',
        appShell: {
            needsServer:
                'Projekte benötigen einen QBase-Server. Setzen Sie VITE_QUBDI_BACKEND_URL und melden Sie sich an, um sie zu nutzen.',
        },
        listPager: {
            defaultNoun: 'Einträge',
            none: 'Keine {{noun}}',
            range: '{{from}}–{{to}} von {{total}} {{noun}}',
            previous: 'Vorherige Seite',
            next: 'Nächste Seite',
        },
        searchInput: {
            clear: 'Suche löschen',
        },
        userPicker: {
            change: 'Anderen Benutzer wählen',
            placeholder: 'Benutzer nach E-Mail suchen…',
            label: 'Benutzer zum Zuweisen suchen',
            matching: 'Passende Benutzer',
            loading: 'Wird geladen…',
            noMatch: 'Kein passender Benutzer, der noch nicht zugewiesen ist.',
            everyone: 'Alle sind bereits zugewiesen.',
            narrow: ' Geben Sie mehr ein, um die Suche einzugrenzen.',
        },
        members: {
            title: 'Mitglieder',
            fromProject:
                'Der Zugriff auf dieses Diagramm stammt aus seinem Projekt. Bitten Sie einen Admin, zu ändern, wer es öffnen oder bearbeiten darf.',
            description:
                'Eigentümer und Bearbeiter können bearbeiten. Betrachter können nur lesen.',
            syncFirst:
                'Synchronisieren Sie dieses Diagramm zuerst mit dem Server, um zu sehen, wer Zugriff hat.',
        },
        twoFactor: {
            title: 'Zwei-Faktor-Authentifizierung',
            codesTitle: 'Wiederherstellungscodes speichern',
            codesDescription:
                'Jeder Code funktioniert nur einmal, falls Sie Ihr Handy verlieren. Sie werden nur jetzt angezeigt.',
            description:
                'Beim Anmelden zusätzlich zum Passwort einen Code aus einer App auf Ihrem Handy verlangen.',
            loading: 'Wird geladen…',
            unavailable:
                'Die Zwei-Faktor-Anmeldung ist auf diesem Server nicht verfügbar. Wer ihn betreibt, kann sie aktivieren, indem er einen Verschlüsselungsschlüssel (SECRETS_KEY) setzt.',
            authenticatorApps:
                'Google Authenticator, Microsoft Authenticator, Authy, 1Password oder eine andere Authenticator-App',
            offText:
                'Sie ist <strong>aus</strong>. Schalten Sie sie ein, und ein gestohlenes Passwort allein verschafft niemandem Zugang zu Ihrem Konto.',
            setUp: 'Einrichten',
            stepInstall: 'Installieren Sie {{apps}} auf Ihrem Handy.',
            stepScan:
                'Scannen Sie diesen Code mit der App oder wählen Sie „Schlüssel eingeben“ und geben Sie den Schlüssel unten ein.',
            qrAlt: 'QR-Code für Ihre Authenticator-App',
            stepType:
                'Geben Sie den 6-stelligen Code ein, den die App jetzt anzeigt.',
            stepPassword:
                'Geben Sie Ihr Passwort ein, um zu bestätigen, dass Sie es sind.',
            turnOn: 'Einschalten',
            cancel: 'Abbrechen',
            recoveryCodes: 'Wiederherstellungscodes',
            copied: 'Kopiert',
            copy: 'Kopieren',
            download: 'Herunterladen',
            savedLabel: 'Ich habe diese Codes gespeichert',
            savedText: 'Ich habe diese Codes an einem sicheren Ort gespeichert',
            done: 'Fertig',
            onText: 'Sie ist <strong>an</strong>{{since}}. {{left}}',
            since: ' seit {{time}}',
            codesLeft_one:
                'Sie haben {{count}} unbenutzten Wiederherstellungscode.',
            codesLeft_other:
                'Sie haben {{count}} unbenutzte Wiederherstellungscodes.',
            renewCodes: 'Neue Wiederherstellungscodes erstellen',
            turnOff: 'Ausschalten',
            renewHelp:
                'Die alten Wiederherstellungscodes funktionieren nicht mehr. Bestätigen Sie mit Ihrem Passwort und einem Code aus der App.',
            disableHelp:
                'Bestätigen Sie mit Ihrem Passwort und einem Code aus der App (oder einem Wiederherstellungscode).',
            password: 'Passwort',
            factor: 'Authenticator- oder Wiederherstellungscode',
            turnOffTwoFactor: 'Zwei-Faktor ausschalten',
            copyFailed:
                'Kopieren fehlgeschlagen. Markieren Sie die Codes und kopieren Sie sie von Hand.',
            fileHeader: 'QBase-Wiederherstellungscodes',
            fileNote:
                'Jeder Code funktioniert nur einmal. Bewahren Sie sie sicher auf.',
        },
        home: {
            roleOwner: 'Admin',
            roleEditor: 'Bearbeiter',
            roleViewer: 'Betrachter',
            title: 'Projekte',
            description:
                'Jedes Projekt ist ein eigener Arbeitsbereich. Öffnen Sie eines, um an seinen Datenbankdiagrammen zu arbeiten.',
            searchPlaceholder: 'Projekte suchen…',
            searchLabel: 'Projekte suchen',
            noMatch: 'Kein Projekt entspricht „{{query}}“.',
            empty: 'Noch keine Projekte',
            adminCreate:
                'Erstellen Sie das erste Projekt im <anchor>Admin-Bereich</anchor>.',
            notAssigned:
                'Sie sind noch keinem Projekt zugewiesen. Bitten Sie einen Admin, Sie zu einem hinzuzufügen.',
            list: 'Projekte',
            diagrams_one: '{{count}} Diagramm',
            diagrams_other: '{{count}} Diagramme',
            noun: 'Projekte',
            pageTitle: 'QBase - Projekte',
        },
    },
    adminProjects: {
        projects: {
            newProject: 'Neues Projekt',
            searchPlaceholder: 'Projekte suchen…',
            searchLabel: 'Projekte suchen',
            sortLabel: 'Projekte sortieren',
            sortHeading: 'Sortieren nach',
            sortNameAsc: 'Name (A bis Z)',
            sortNameDesc: 'Name (Z bis A)',
            sortNewest: 'Neueste zuerst',
            sortOldest: 'Älteste zuerst',
            listLabel: 'Projekte',
            loading: 'Wird geladen…',
            noMatch: 'Kein Projekt entspricht „{{query}}“.',
            none: 'Noch keine Projekte.',
            members_one: '{{count}} Mitglied',
            members_other: '{{count}} Mitglieder',
            diagrams_one: '{{count}} Diagramm',
            diagrams_other: '{{count}} Diagramme',
            pagerNoun: 'Projekte',
            projectLabel: 'Projekt {{name}}',
            noDescription: 'Keine Beschreibung',
            openWorkspace: 'Arbeitsbereich öffnen',
            tabMembers: 'Mitglieder',
            tabSettings: 'Einstellungen',
            emptyTitle: 'Noch keine Projekte',
            emptyBody:
                'Ein Projekt enthält Diagramme und legt fest, wer sie sehen darf. Erstellen Sie das erste und wählen Sie dann seine Personen.',
            selectPrompt:
                'Wählen Sie ein Projekt, um zu verwalten, wer darauf zugreifen darf.',
            roleViewer: 'Betrachter',
            roleEditor: 'Bearbeiter',
            createdTitle: 'Projekt erstellt',
            createdBody:
                '{{name}} ist bereit. Fügen Sie die Personen hinzu, die es nutzen dürfen.',
            addedTitle: '{{email}} hinzugefügt',
            addedBody: 'Als {{role}} in {{project}}.',
            roleChangedTitle: '{{email}} ist jetzt {{role}}',
            removedTitle: '{{email}} entfernt',
            removedBody: 'Hat keinen Zugriff mehr auf {{project}}.',
            undoAlt: 'Rückgängig: {{email}} wieder Zugriff geben',
            undo: 'Rückgängig',
            savedTitle: 'Änderungen gespeichert',
            deletedTitle: 'Projekt gelöscht',
        },
        members: {
            roleViewer: 'Betrachter',
            roleEditor: 'Bearbeiter',
            helpEditor:
                'Kann Diagramme in diesem Projekt erstellen und bearbeiten',
            helpViewer: 'Kann veröffentlichte Diagramme nur lesen',
            intro: 'Admins haben immer vollen Zugriff. Alle anderen sehen nur die Projekte, denen sie zugewiesen sind.',
            addPerson: 'Person hinzufügen',
            permissionNew: 'Berechtigung für neues Mitglied',
            assign: 'Zuweisen',
            assignedUsers: 'Zugewiesene Benutzer',
            nobody: 'Noch niemand zugewiesen. Suchen Sie oben nach einer Person, um ihr Zugriff zu geben.',
            permissionFor: 'Berechtigung für {{email}}',
            removeLabel: '{{email}} entfernen',
            remove: 'Entfernen',
        },
        settings: {
            detailsLabel: 'Projektdetails',
            projectName: 'Projektname',
            description: 'Beschreibung',
            descriptionPlaceholder:
                'Wofür die Diagramme in diesem Projekt gedacht sind',
            webAddress:
                'Webadresse: <code>{{path}}</code>. Wird das Projekt umbenannt, ändert sie sich.',
            saveChanges: 'Änderungen speichern',
            discard: 'Verwerfen',
            deleteLabel: 'Projekt löschen',
            deleteHeading: 'Dieses Projekt löschen',
            removes:
                'Entfernt das Projekt endgültig, mit allen Diagrammen samt Verlauf und Freigabelinks und den zugewiesenen Personen.',
            deleteButton: 'Projekt löschen',
            confirmTitle: 'Projekt löschen?',
            confirmBody:
                '<strong>{{name}}</strong>, alle seine Diagramme und die Zuweisungen seiner Mitglieder werden gelöscht. Dies kann nicht rückgängig gemacht werden.',
            confirmPrompt:
                'Geben Sie zur Bestätigung den Projektnamen ein: <strong>{{name}}</strong>',
            confirmItsYou:
                'Beim Löschen eines Projekts wird alles darin entfernt. Geben Sie Ihr eigenes Passwort ein, um zu bestätigen, dass Sie es sind.',
            confirmItsYouCode:
                'Beim Löschen eines Projekts wird alles darin entfernt. Geben Sie Ihr eigenes Passwort und einen Code aus Ihrer Authenticator-App (oder einen Wiederherstellungscode) ein, um zu bestätigen, dass Sie es sind.',
            cancel: 'Abbrechen',
        },
        newProject: {
            title: 'Neues Projekt',
            description:
                'Ein Projekt enthält Diagramme und legt fest, wer sie sehen darf. Die Personen wählen Sie gleich danach.',
            formLabel: 'Projekt erstellen',
            name: 'Projektname',
            optionalDescription: 'Beschreibung (optional)',
            cancel: 'Abbrechen',
            create: 'Projekt erstellen',
        },
        links: {
            revokedTitle: 'Link widerrufen',
            revokedBody:
                'Seine Adresse öffnet das Diagramm für niemanden mehr.',
            title: 'Freigabelinks',
            description:
                '{{title}}. Die Adresse eines Links wird nur einmal angezeigt, und zwar der Person, die ihn erstellt hat, daher kann sie hier nicht aufgelistet werden; der Link kann beendet werden.',
            close: 'Schließen',
        },
        diagrams: {
            searchPlaceholder: 'Diagramme nach Titel suchen…',
            searchLabel: 'Diagramme suchen',
            colDiagram: 'Diagramm',
            colProject: 'Projekt',
            colOwner: 'Eigentümer',
            colUpdated: 'Aktualisiert',
            colPublished: 'Veröffentlicht',
            colEditing: 'In Bearbeitung',
            colShareLinks: 'Freigabelinks',
            loading: 'Wird geladen…',
            noMatch: 'Kein Diagrammtitel entspricht „{{query}}“.',
            noMatchInProject:
                'Kein Diagrammtitel in {{project}} entspricht „{{query}}“.',
            projectEmpty: '{{project}} hat keine Diagramme.',
            none: 'Es gibt noch keine Diagramme.',
            openInEditor: 'Im Editor öffnen',
            unknown: 'Unbekannt',
            deletedUser: 'Gelöschter Benutzer',
            never: 'Nie',
            someone: 'Jemand',
            noOne: 'Niemand',
            linksNone: 'Keine',
            linksLabel: 'Freigabelinks von {{title}}: {{count}} aktiv',
            linksActive: '{{count}} aktiv',
            pagerNoun: 'Diagramme',
        },
        overview: {
            updated: 'Aktualisiert {{time}}',
            refresh: 'Aktualisieren',
            figuresError: 'Die Zahlen konnten nicht geladen werden: {{error}}',
            loadingFigures: 'Zahlen werden geladen',
            tileUsers: 'Benutzer',
            tileProjects: 'Projekte',
            tileDiagrams: 'Diagramme',
            tileLinks: 'Offene Freigabelinks',
            tileEditing: 'Gerade in Bearbeitung',
            tileDrift: 'Abweichungsprüfungen, letzte 24 Stunden',
            usersActive: '{{value}} aktiv',
            admins_one: '{{formatted}} Admin',
            admins_other: '{{formatted}} Admins',
            usersSignedIn: '{{value}} jetzt angemeldet',
            diagramsPublished: '{{value}} veröffentlicht',
            latestTitle: 'Letzte Aktivität',
            seeAll: 'Gesamte Aktivität anzeigen',
            latestError:
                'Die letzte Aktivität konnte nicht geladen werden: {{error}}',
            loading: 'Wird geladen…',
            nothing: 'Es ist noch nichts passiert.',
            dayAndTime: '{{day}}, {{time}}',
        },
        chart: {
            title: 'Aktivität, letzte 7 Tage',
            subtitle:
                'Ereignisse pro Tag. Speichervorgänge werden nicht gezählt.',
            view: 'Ansicht',
            chart: 'Diagramm',
            table: 'Tabelle',
            events_one: '{{formatted}} Ereignis',
            events_other: '{{formatted}} Ereignisse',
            dayEvents: '{{day}}: {{events}}',
            today: 'Heute',
            todayTag: 'heute',
            caption: 'Ereignisse pro Tag',
            colDay: 'Tag',
            colEvents: 'Ereignisse',
            summaryNone: 'In den letzten 7 Tagen ist nichts passiert.',
            summary: '{{events}} in 7 Tagen.',
            summaryBusiest:
                '{{events}} in 7 Tagen, am meisten am {{day}} ({{busiest}}).',
        },
        activity: {
            what: 'Was',
            kindLabel: 'Art der Aktivität',
            who: 'Wer',
            chooseWho: 'Wählen, wer es getan hat',
            anyone: 'Beliebig',
            everyone: 'Aktivität aller anzeigen',
            from: 'Von',
            to: 'Bis',
            showSaves: 'Jeden Speichervorgang anzeigen',
            diagramChip: 'Diagramm: {{label}}',
            showEveryDiagram: 'Jedes Diagramm anzeigen',
            clearFilters: 'Filter zurücksetzen',
            exporting: 'Wird exportiert…',
            exportCsv: 'CSV exportieren',
            refresh: 'Aktualisieren',
            loading: 'Wird geladen…',
            noMatch: 'Nichts entspricht diesen Filtern.',
            empty: 'Es ist noch nichts passiert.',
            savesHidden:
                ' Speichervorgänge sind ausgeblendet: Aktivieren Sie „Jeden Speichervorgang anzeigen“, um sie einzuschließen.',
            shown: '{{count}} angezeigt',
            shownAll: '{{count}} angezeigt, das ist alles',
            loadMore: 'Mehr laden',
            exportedTitle: 'Aktivität exportiert',
            exportedTruncated:
                'Die neuesten {{rows}} Zeilen. Es gab weitere Treffer: Grenzen Sie den Zeitraum ein, um den Rest zu erhalten.',
            exportedRows_one: '{{count}} Zeile als CSV gespeichert.',
            exportedRows_other: '{{count}} Zeilen als CSV gespeichert.',
            groupAll: 'Gesamte Aktivität',
            groupUsers: 'Benutzer',
            groupProjects: 'Projekte und Zugriff',
            groupDiagrams: 'Diagramme',
            groupSharing: 'Freigabelinks',
            groupChecks: 'Datenbankabweichung und Lint',
            groupExports: 'Exporte',
            today: 'Heute',
            yesterday: 'Gestern',
            showOnlyPerson: 'Nur anzeigen, was {{name}} getan hat',
            showOnlyDiagram: 'Nur die Aktivität zu {{name}} anzeigen',
        },
        ago: {
            justNow: 'gerade eben',
            rightNow: 'jetzt',
            past: 'vor {{unit}}',
            future: 'in {{unit}}',
            second_one: '{{count}} Sekunde',
            second_other: '{{count}} Sekunden',
            minute_one: '{{count}} Minute',
            minute_other: '{{count}} Minuten',
            hour_one: '{{count}} Stunde',
            hour_other: '{{count}} Stunden',
            day_one: '{{count}} Tag',
            day_other: '{{count}} Tagen',
            week_one: '{{count}} Woche',
            week_other: '{{count}} Wochen',
            month_one: '{{count}} Monat',
            month_other: '{{count}} Monaten',
            year_one: '{{count}} Jahr',
            year_other: '{{count}} Jahren',
        },
        sentence: {
            deletedUser: 'Ein gelöschter Benutzer',
            deletedDiagram: 'ein gelöschtes Diagramm',
            deletedProject: 'ein gelöschtes Projekt',
            deletedTarget: 'einen gelöschten Benutzer',
            deletedConnection: 'eine Verbindung',
            inProject: ' in ',
            accessAnyone: 'jeder mit dem Link',
            accessSignedIn: 'nur angemeldete Benutzer',
            accessOff: 'aus',
            madeAgo: 'erstellt {{ago}}',
            details: ' ({{details}})',
            listSeparator: ', ',
            listAnd: '{{list}} und {{last}}',
            changedPassword: 'Passwort',
            changedAdmin: 'Admin-Zugriff',
            changedStatus: 'Status',
            userRegister: ' registrierte sich als erster Admin',
            userCreate: ' erstellte das Konto von ',
            userUpdateChanged: ' änderte {{what}} von ',
            userUpdate: ' aktualisierte das Konto von ',
            userDelete: ' löschte das Konto von ',
            userDisable: ' deaktivierte das Konto von ',
            userEnable: ' aktivierte das Konto von ',
            userSignOutBefore: ' meldete ',
            userSignOutAfter: ' überall ab',
            userSignIn: ' meldete sich an',
            userLogout: ' meldete sich ab',
            userSignInFailed:
                ' hatte eine fehlgeschlagene Anmeldung oder Passwortprüfung',
            userPasswordCheckFailed: ' gab ein falsches aktuelles Passwort ein',
            userLocked: ' wurde wegen zu vieler Fehlversuche gesperrt',
            userPasswordChange: ' änderte sein Passwort',
            mfaSetup: ' begann mit der Einrichtung der Zwei-Faktor-Anmeldung',
            mfaEnable: ' schaltete die Zwei-Faktor-Anmeldung ein',
            mfaDisable: ' schaltete die Zwei-Faktor-Anmeldung aus',
            mfaResetCli:
                ': Zwei-Faktor-Anmeldung wurde über die Befehlszeile zurückgesetzt',
            mfaReset: ' setzte die Zwei-Faktor-Anmeldung von ',
            mfaRecoveryUsed: ' verwendete einen Wiederherstellungscode',
            mfaRecoveryRenew: ' erstellte neue Wiederherstellungscodes',
            mfaFailed: ' gab einen falschen Zwei-Faktor-Code ein',
            projectCreate: ' erstellte das Projekt ',
            projectUpdate: ' änderte das Projekt ',
            projectDelete: ' löschte das Projekt ',
            projectMemberGave: ' gab ',
            projectMemberAccess: ' {{role}}-Zugriff auf ',
            projectMemberChanged: ' änderte den Zugriff von ',
            projectMemberTo: ' auf ',
            projectMemberRemoveBefore: ' entfernte ',
            projectMemberRemoveAfter: ' aus ',
            diagramCreate: ' erstellte das Diagramm ',
            diagramUpdate: ' speicherte ',
            diagramDelete: ' löschte das Diagramm ',
            diagramPublish: ' veröffentlichte ',
            diagramVersion: ' v{{version}}',
            shareCreate: ' erstellte einen Freigabelink für ',
            shareCreateAccess: ' ({{access}})',
            shareUpdate: ' änderte einen Freigabelink von ',
            shareUpdateAccess: ' auf {{access}}',
            shareRevoke: ' widerrief einen Freigabelink von ',
            shareRegenerate:
                ' erzeugte eine neue Adresse für einen Freigabelink von ',
            connectionCreate: ' speicherte die Verbindung ',
            connectionUpdate: ' änderte die Verbindung ',
            connectionDelete: ' löschte die Verbindung ',
            commentCreate: ' fügte einen Kommentar hinzu zu ',
            commentUpdate: ' bearbeitete einen Kommentar zu ',
            commentResolve: ' erledigte einen Kommentar zu ',
            commentDelete: ' löschte einen Kommentar zu ',
            driftConfigure:
                ' änderte die Datenbankabweichungs-Einstellungen von ',
            driftCheck: ' prüfte die Datenbankabweichung von ',
            driftDismiss: ' verwarf die Datenbankabweichung von ',
            lintConfigure: ' änderte die Lint-Einstellungen von ',
            introspectHost: ' las die Datenbank auf {{host}}',
            introspect: ' las eine Datenbank',
            auditExport: ' exportierte das Aktivitätsprotokoll',
            auditExportRows_one:
                ' exportierte das Aktivitätsprotokoll ({{count}} Zeile)',
            auditExportRows_other:
                ' exportierte das Aktivitätsprotokoll ({{count}} Zeilen)',
            unknownAction: ' führte {{action}} aus',
        },
    },
    adminUsers: {
        shell: {
            title: 'QBase - Admin',
            titleWithSection: 'QBase - Admin - {{section}}',
            backToEditor: 'Zurück zum Editor',
            topNavLabel: 'Administration',
            notFound: 'Diese Seite wurde leider nicht gefunden.',
        },
        nav: {
            ariaLabel: 'Admin-Bereiche',
        },
        sections: {
            overview: {
                label: 'Übersicht',
                description:
                    'Summen für Benutzer, Projekte, Diagramme und Freigabelinks sowie die letzte Aktivität.',
            },
            projects: {
                label: 'Projekte',
                description:
                    'Diagramme in Projekten organisieren und festlegen, wer auf welches zugreifen darf.',
            },
            users: {
                label: 'Benutzer',
                description:
                    'Benutzer anlegen, Admins festlegen und Konten ein- oder ausschalten.',
            },
            diagrams: {
                label: 'Diagramme',
                description:
                    'Jedes Diagramm mit Projekt, Eigentümer und Freigabelinks, damit ein Link widerrufen werden kann.',
            },
            activity: {
                label: 'Aktivität',
                description:
                    'Wer wann was getan hat, neueste zuerst: Veröffentlichungen, Freigabelinks und Änderungen an Benutzern und Projekten.',
            },
        },
        projectFilter: {
            searchPlaceholder: 'Projekte suchen…',
            searchLabel: 'Projekte suchen',
            matchingProjects: 'Passende Projekte',
            loading: 'Wird geladen…',
            noMatch: 'Kein Projekt passt.',
            noProjects: 'Es gibt keine Projekte.',
            narrow: 'Geben Sie mehr ein, um die Suche einzugrenzen.',
            choose: 'Projekt wählen',
            all: 'Alle Projekte',
            showEvery: 'Jedes Projekt anzeigen',
        },
        newUser: {
            title: 'Neuer Benutzer',
            description:
                'Personen können sich nicht selbst registrieren. Legen Sie ihr Konto hier an und weisen Sie sie dann Projekten zu.',
            formLabel: 'Benutzer erstellen',
            email: 'E-Mail',
            temporaryPassword: 'Temporäres Passwort',
            confirmCreate:
                'QAuth legt das Konto an und fragt deshalb nach Ihrem eigenen Passwort, um zu bestätigen, dass Sie es sind.',
            confirmCreateCode:
                'QAuth legt das Konto an und fragt deshalb nach Ihrem eigenen Passwort und einem Code aus Ihrer Authenticator-App (oder einem Wiederherstellungscode).',
            makeAdmin: 'Diesen Benutzer zum Admin machen',
            cancel: 'Abbrechen',
            create: 'Benutzer erstellen',
        },
        sessions: {
            unknownBrowser: 'Unbekannter Browser',
            browserOn: '{{browser}} auf {{system}}',
            title: 'Sitzungen',
            description:
                '{{email}}. Ein Konto hat eine aktive Sitzung: Eine Anmeldung an anderer Stelle beendet die vorherige.',
            loading: 'Wird geladen…',
            none: 'Nirgends angemeldet.',
            listLabel: 'Aktive Sitzungen',
            signedIn: 'Angemeldet',
            lastActive: ', zuletzt aktiv',
            close: 'Schließen',
            signOutEverywhere: 'Überall abmelden',
            signedOutTitle: 'Abgemeldet',
            alreadySignedOutTitle: 'Bereits abgemeldet',
            signedOutDescription: '{{email}} wurde überall abgemeldet.',
            notSignedInDescription: '{{email}} war nicht angemeldet.',
        },
        users: {
            bulkEnabled_one: '{{count}} Benutzer aktiviert',
            bulkEnabled_other: '{{count}} Benutzer aktiviert',
            bulkDisabled_one: '{{count}} Benutzer deaktiviert',
            bulkDisabled_other: '{{count}} Benutzer deaktiviert',
            bulkDeleted_one: '{{count}} Benutzer gelöscht',
            bulkDeleted_other: '{{count}} Benutzer gelöscht',
            nothingToChange: 'Nichts zu ändern',
            nothingToChangeDescription:
                'Sie waren bereits in diesem Zustand oder existieren nicht mehr.',
            leftAsTheyWere_one: '{{count}} Konto unverändert gelassen.',
            leftAsTheyWere_other: '{{count}} Konten unverändert gelassen.',
            createdTitle: 'Benutzer erstellt',
            createdDescription:
                '{{email}} kann sich jetzt anmelden. Weisen Sie die Person als Nächstes Projekten zu.',
            searchPlaceholder: 'Benutzer nach E-Mail suchen…',
            searchLabel: 'Benutzer suchen',
            newUser: 'Neuer Benutzer',
            filterByStatus: 'Nach Status filtern',
            filterAll: 'Alle',
            filterActive: 'Aktiv',
            filterDisabled: 'Deaktiviert',
            selected: '{{count}} ausgewählt',
            bulkToolbar: 'Aktionen für die ausgewählten Benutzer',
            enableSelected: 'Ausgewählte Benutzer aktivieren',
            disableSelected: 'Ausgewählte Benutzer deaktivieren',
            deleteSelected: 'Ausgewählte Benutzer löschen',
            enable: 'Aktivieren',
            disable: 'Deaktivieren',
            delete: 'Löschen',
            clearSelection: 'Auswahl aufheben',
            selectAll: 'Alle Benutzer auf dieser Seite auswählen',
            colEmail: 'E-Mail',
            colRole: 'Rolle',
            colStatus: 'Status',
            colLastSignIn: 'Letzte Anmeldung',
            colProjects: 'Projekte',
            colActions: 'Aktionen',
            loading: 'Wird geladen…',
            noMatch: 'Kein Benutzer entspricht „{{query}}“.',
            noActive: 'Keine aktiven Benutzer.',
            noDisabled: 'Keine deaktivierten Benutzer.',
            noUsers: 'Noch keine Benutzer.',
            selectUser: '{{email}} auswählen',
            cannotSelectSelf: 'Sie können sich nicht selbst auswählen',
            you: '(Sie)',
            admin: 'Admin',
            member: 'Mitglied',
            active: 'Aktiv',
            disabled: 'Deaktiviert',
            twoFactorBadge: '2FA',
            twoFactorHint:
                'Meldet sich zusätzlich zum Passwort mit einer Authenticator-App an',
            never: 'Nie',
            signedInNow: 'Angemeldet',
            adminRemoved: 'Admin entzogen',
            madeAdmin: 'Zum Admin gemacht',
            removeAdmin: 'Admin entziehen',
            makeAdmin: 'Zum Admin machen',
            makeAdminTitle: 'Diese Person zum Admin machen?',
            makeAdminDescription:
                '{{email}} kann alles tun, was ein Administrator darf: Benutzer, Projekte und alle Diagramme verwalten.',
            confirmGrant:
                'Dies gibt jemandem volle Administratorrechte. Geben Sie Ihr eigenes Passwort ein, um zu bestätigen, dass Sie es sind.',
            confirmGrantCode:
                'Dies gibt jemandem volle Administratorrechte. Geben Sie Ihr eigenes Passwort und einen Code aus Ihrer Authenticator-App (oder einen Wiederherstellungscode) ein, um zu bestätigen, dass Sie es sind.',
            userDisabled: 'Benutzer deaktiviert',
            userEnabled: 'Benutzer aktiviert',
            resetPasswordOf: 'Passwort von {{email}} zurücksetzen',
            resetPassword: 'Passwort zurücksetzen',
            resetTwoFactorOf: 'Zwei-Faktor von {{email}} zurücksetzen',
            resetTwoFactorHint: 'Zwei-Faktor zurücksetzen (Handy verloren)',
            sessionsOf: 'Sitzungen von {{email}}',
            sessions: 'Sitzungen',
            useSignOut: 'Verwenden Sie Abmelden im Kontomenü',
            deleteOf: '{{email}} löschen',
            deleteUserHint: 'Benutzer löschen',
            deleteUserConfirm: 'Benutzer löschen',
            cannotDeleteSelf: 'Sie können sich nicht selbst löschen',
            pagerNoun: 'Benutzer',
            resetDescription:
                'Legen Sie ein neues Passwort für {{email}} fest. Die Person wird überall abgemeldet.',
            passwordChanged: 'Passwort geändert',
            signedOutEverywhere: '{{email}} wurde überall abgemeldet.',
            newPassword: 'Neues Passwort',
            setPassword: 'Passwort festlegen',
            deleteTitle: 'Benutzer löschen?',
            deleteDescription:
                '{{email}} verliert sofort den Zugriff. Von der Person erstellte Diagramme bleiben bei ihren Projekten und gehen an Sie über.',
            cancel: 'Abbrechen',
            userDeleted: 'Benutzer gelöscht',
            resetMfaTitle: 'Zwei-Faktor-Anmeldung zurücksetzen?',
            resetMfaDescription:
                '{{email}} wird überall abgemeldet und kann sich danach allein mit dem Passwort anmelden. Verwenden Sie dies, wenn die Person Handy und Wiederherstellungscodes verloren hat. Im Kontomenü kann sie die Zwei-Faktor-Anmeldung erneut einrichten.',
            resetMfaAction: 'Zwei-Faktor zurücksetzen',
            confirmItsYou:
                'Dies ändert einen anderen Administrator. Geben Sie Ihr eigenes Passwort ein, um zu bestätigen, dass Sie es sind.',
            confirmItsYouCode:
                'Dies ändert einen anderen Administrator. Geben Sie Ihr eigenes Passwort und einen Code aus Ihrer Authenticator-App (oder einen Wiederherstellungscode) ein, um zu bestätigen, dass Sie es sind.',
            ownPassword: 'Ihr Passwort',
            ownCode: 'Ihr Code',
            mfaResetDone: 'Zwei-Faktor zurückgesetzt',
            bulkDeleteTitle_one: '{{count}} Benutzer löschen?',
            bulkDeleteTitle_other: '{{count}} Benutzer löschen?',
            bulkDisableTitle_one: '{{count}} Benutzer deaktivieren?',
            bulkDisableTitle_other: '{{count}} Benutzer deaktivieren?',
            bulkDeleteDescription:
                'Sie verlieren sofort den Zugriff und die Konten können nicht wiederhergestellt werden. Von ihnen erstellte Diagramme bleiben bei ihren Projekten und gehen an Sie über.',
            bulkDisableDescription:
                'Sie werden sofort abgemeldet und können sich nicht anmelden, bis Sie sie wieder aktivieren. Ihre Diagramme und ihr Projektzugriff bleiben unverändert.',
            bulkDeleteAction_one: '{{count}} Benutzer löschen',
            bulkDeleteAction_other: '{{count}} Benutzer löschen',
            bulkDisableAction_one: '{{count}} Benutzer deaktivieren',
            bulkDisableAction_other: '{{count}} Benutzer deaktivieren',
        },
    },
    database: {
        connections: {
            title: 'Datenbankverbindungen',
            titleNew: 'Neue Verbindung',
            titleEdit: 'Verbindung bearbeiten',
            descriptionList:
                'Gespeichert für {{project}}. Die Bearbeiter nutzen sie zum Importieren, erneuten Synchronisieren und Prüfen auf Abweichungen. Passwörter werden verschlüsselt gespeichert und nie wieder angezeigt.',
            descriptionForm:
                'Verbindet sich schreibgeschützt, um das Schema zu lesen.',
            noStore:
                'Dieser Server kann noch keine Passwörter speichern, daher kann keine Verbindung gespeichert werden. Wer ihn betreibt, muss <code>CONNECTION_KEY</code> (mindestens 32 Zeichen) setzen und ihn neu starten.',
            loading: 'Wird geladen…',
            empty: 'Noch keine Verbindungen.',
            listLabel: 'Verbindungen',
            editAria: '{{name}} bearbeiten',
            deleteAria: '{{name}} löschen',
            add: 'Verbindung hinzufügen',
            namePlaceholder: 'Name, z. B. Produktions-Replikat',
            nameLabel: 'Name',
            dialectLabel: 'Datenbanktyp',
            host: 'Host',
            port: 'Port',
            database: 'Datenbank',
            user: 'Benutzer',
            password: 'Passwort',
            passwordMoves:
                'Passwort (erforderlich, um Host, Port oder Typ zu ändern)',
            passwordKeep:
                'Passwort (leer lassen, um das gespeicherte zu behalten)',
            ssl: 'SSL / TLS verwenden',
            sslOff: 'SSL / TLS ist aus: Passwort und Schema werden unverschlüsselt übertragen. Verwenden Sie dies nur in einem vertrauenswürdigen Netzwerk.',
            trustCertificate: 'Serverzertifikat vertrauen',
            testNeedsPassword:
                'Geben Sie das Passwort ein, um die Verbindung zu testen',
            test: 'Verbindung testen',
            back: 'Zurück',
            working: 'Wird ausgeführt…',
            save: 'Speichern',
            tested_one:
                'Verbunden mit {{database}}. {{count}} Schema gefunden.',
            tested_other:
                'Verbunden mit {{database}}. {{count}} Schemas gefunden.',
            deleteTitle: 'Diese Verbindung löschen?',
            deleteBody:
                '„{{name}}“ wird für alle in {{project}} entfernt. Alles, was sie verwendet, etwa eine Abweichungsprüfung, benötigt eine andere Verbindung.',
            cancel: 'Abbrechen',
            delete: 'Löschen',
        },
        importFromDb: {
            badMetadata:
                'Der Server hat Metadaten in einem unerwarteten Format zurückgegeben.',
            title: 'Aus Datenbank importieren',
            descriptionConnect:
                'Verbinden Sie sich schreibgeschützt, um das Schema zu lesen. Die Zugangsdaten werden nur für diese Anfrage verwendet, es sei denn, Sie speichern die Verbindung.',
            descriptionSelect:
                'Wählen Sie die Schemas und Tabellen zum Importieren.',
            descriptionPreview: 'Prüfen Sie, was erstellt wird.',
            savedConnection: 'Gespeicherte Verbindung',
            newConnection: 'Neue Verbindung',
            dialectLabel: 'Datenbanktyp',
            host: 'Host',
            port: 'Port',
            database: 'Datenbank',
            user: 'Benutzer',
            password: 'Passwort',
            passwordSaved:
                'Passwort (leer lassen, um das gespeicherte zu verwenden)',
            ssl: 'SSL / TLS verwenden',
            sslOff: 'SSL / TLS ist aus: Passwort und Schema werden unverschlüsselt übertragen. Verwenden Sie dies nur in einem vertrauenswürdigen Netzwerk.',
            trustCertificate: 'Serverzertifikat vertrauen',
            saveAsPlaceholder: 'Diese Verbindung speichern als… (optional)',
            saveAsLabel: 'Verbindung speichern als',
            connect: 'Verbinden',
            connecting: 'Verbindung wird hergestellt…',
            noTables: 'In dieser Datenbank wurden keine Tabellen gefunden.',
            showMore: 'Mehr anzeigen ({{remaining}} weitere)',
            schemaAria: 'Schema {{schema}}',
            viewSuffix: ' (Sicht)',
            back: 'Zurück',
            next: 'Weiter',
            diagramName: 'Diagrammname',
            tables_one: '{{count}} Tabelle',
            tables_other: '{{count}} Tabellen',
            views_one: ' und {{count}} Sicht',
            views_other: ' und {{count}} Sichten',
            schemas_one: '{{count}} Schema',
            schemas_other: '{{count}} Schemas',
            summary:
                '{{tables}}{{views}} aus {{schemas}} ({{list}}). Beziehungen zwischen den ausgewählten Tabellen werden ebenfalls importiert.',
            create: 'Diagramm erstellen',
            creating: 'Wird erstellt…',
        },
        changes: {
            none: 'keiner',
            groupTables: 'Tabellen',
            groupColumns: 'Spalten',
            groupIndexes: 'Indizes',
            groupRelationships: 'Beziehungen',
            addTable: 'Tabelle {{key}} hinzufügen',
            addView: 'View {{key}} hinzufügen',
            removeTable: 'Tabelle {{key}} entfernen',
            removeView: 'View {{key}} entfernen',
            tableComment: 'Beschreibung von {{table}} ändern',
            columnAdded: 'Spalte {{table}}.{{column}} hinzufügen ({{type}})',
            columnRemoved: 'Spalte {{table}}.{{column}} entfernen',
            columnChanged: 'Spalte {{table}}.{{column}} ändern: {{changes}}',
            indexAdded: 'Index {{name}} auf {{table}} hinzufügen ({{columns}})',
            indexAddedUnique:
                'Eindeutigen Index {{name}} auf {{table}} hinzufügen ({{columns}})',
            indexRemoved:
                'Index {{name}} auf {{table}} entfernen ({{columns}})',
            indexRemovedUnique:
                'Eindeutigen Index {{name}} auf {{table}} entfernen ({{columns}})',
            relationshipAdded:
                'Beziehung {{name}} hinzufügen: {{from}}({{fromColumns}}) → {{to}}({{toColumns}})',
            relationshipRemoved:
                'Beziehung {{name}} entfernen: {{from}}({{fromColumns}}) → {{to}}({{toColumns}})',
            relationshipChanged:
                'Beziehung {{name}} ändern: jetzt {{from}}({{fromColumns}}) → {{to}}({{toColumns}})',
            renameHint: '{{from}} wurde möglicherweise in {{to}} umbenannt',
            renameTable:
                'Tabelle {{from}} → {{to}} umbenennen (Position, Farbe und Beziehungen bleiben)',
            renameColumn: 'Spalte {{table}}.{{from}} → {{to}} umbenennen',
            fieldType: 'Typ {{from}} → {{to}}',
            nullable: 'jetzt nullable',
            notNull: 'jetzt NOT NULL',
            primaryKey: 'jetzt Primärschlüssel',
            notPrimaryKey: 'kein Primärschlüssel mehr',
            unique: 'jetzt eindeutig',
            notUnique: 'nicht mehr eindeutig',
            autoIncrement: 'jetzt Auto-Inkrement',
            notAutoIncrement: 'kein Auto-Inkrement mehr',
            fieldDefault: 'Standardwert {{from}} → {{to}}',
            fieldLength: 'Länge {{from}} → {{to}}',
            fieldPrecision: 'Genauigkeit {{from}} → {{to}}',
            fieldScale: 'Skalierung {{from}} → {{to}}',
            fieldComment: 'Beschreibung geändert',
        },
        resync: {
            title: 'Erneut aus Datenbank synchronisieren',
            description:
                'Änderungen aus der laufenden Datenbank übernehmen. Layout, Farben, Bereiche, Notizen und Beschreibungen bleiben erhalten.',
            noSource:
                'Dieses Diagramm wurde in diesem Browser nicht aus einer Datenbank importiert, daher gibt es keine Quelle zum erneuten Synchronisieren. Verwenden Sie „Aus Datenbank importieren“, um eine zu erstellen.',
            lastSynced: 'Zuletzt synchronisiert {{date}}.',
            passwordLabel: 'Datenbankpasswort',
            passwordRequired:
                'Geben Sie das Datenbankpasswort ein, um fortzufahren.',
            checking: 'Wird geprüft…',
            check: 'Auf Änderungen prüfen',
            clean: 'Keine Änderungen. Das Diagramm stimmt mit der Datenbank überein.',
            possibleRenames: 'Mögliche Umbenennungen',
            back: 'Zurück',
            applying: 'Wird angewendet…',
            apply: '{{n}} ausgewählte anwenden',
            applied: '{{n}} Änderung(en) angewendet',
            serverNotUpdated:
                'Hier angewendet, aber die Serverkopie wurde nicht aktualisiert',
        },
        drift: {
            badgeFailed: 'Prüfung fehlgeschlagen',
            badge: 'Abweichung: {{total}}',
            severity: {
                breaking: 'Kritisch',
                warning: 'Warnung',
                info: 'Info',
            },
            control: 'Abweichung',
            title: 'Datenbankabweichung',
            description:
                'Vergleicht dieses Diagramm mit der laufenden Datenbank und zeigt, wo sie nicht mehr übereinstimmen.',
            notOnServer:
                'Dieses Diagramm ist noch nicht auf dem Server. Es wird beim Speichern der Einstellungen automatisch hochgeladen.',
            nothing: 'Nichts.',
            savedConnection: 'Gespeicherte Verbindung',
            chooseConnection: 'Gespeicherte Verbindung wählen',
            addConnection: 'Verbindung hinzufügen',
            manageConnections: 'Verbindungen verwalten',
            noConnections:
                'In diesem Projekt gibt es noch keine gespeicherte Verbindung. Fügen Sie die Datenbank hinzu, die dieses Diagramm beschreibt, um es damit zu vergleichen.',
            webhookLabel: 'Webhook-URL',
            webhookPlaceholder:
                'Webhook-URL (optional): erhält einen JSON-POST, wenn eine Abweichung gefunden wird',
            webhookSaved:
                'Webhook für {{host}} gespeichert: Geben Sie eine neue URL ein, um ihn zu ersetzen',
            removeWebhook: 'Webhook entfernen',
            webhookRemoved:
                'Der gespeicherte Webhook wird beim nächsten Klick auf „Jetzt prüfen“ entfernt',
            working: 'Wird ausgeführt…',
            checkNow: 'Jetzt prüfen',
            lastCheck: 'Letzte Prüfung {{date}}:',
            statusClean: 'keine Abweichung',
            statusError: 'Prüfung fehlgeschlagen',
            statusDrifted: '{{n}} Unterschied(e)',
            webhookSuffix: ' · Webhook {{url}}',
            onlyInDatabase: 'Nur in der Datenbank',
            onlyInDiagram: 'Nur im Diagramm',
            differs: 'Definitionen weichen ab',
            hint: 'Hinweis: {{hint}}',
            notImported:
                'Dieses Diagramm wurde in diesem Browser nicht aus einer Datenbank importiert',
            update: 'Diagramm aus Datenbank aktualisieren',
            dismissed: 'Verworfen',
            dismiss: 'Verwerfen',
            noCheckYet:
                'Es wurde noch keine Prüfung ausgeführt. Wählen Sie eine Verbindung und klicken Sie auf „Jetzt prüfen“.',
            thisProject: 'dieses Projekt',
        },
        getLatest: {
            failedTitle: 'Die neueste Version konnte nicht abgerufen werden',
            title: 'Neueste Version abrufen?',
            description:
                '„{{name}}“ wird durch die im Projekt gespeicherte Version ersetzt. Änderungen daran, die nicht im Projekt gespeichert wurden, gehen verloren.',
            cancel: 'Abbrechen',
            confirm: 'Neueste abrufen',
            aria: 'Neueste Version vom Server abrufen',
        },
        lint: {
            button: 'Lint',
            panel: 'Lint',
            heading:
                'Schema-Lint ({{errors}} Fehler, {{warnings}} Warnungen, {{info}} Infos)',
            settings: 'Lint-Einstellungen',
            close: 'Lint schließen',
            clean: 'Keine Probleme gefunden.',
            severityTitle: {
                error: 'Fehler',
                warning: 'Warnungen',
                info: 'Infos',
            },
            showOnCanvas: 'Auf der Zeichenfläche anzeigen',
            fix: 'Beheben',
            fixStaleTitle: 'Diese Korrektur ist nicht mehr anwendbar',
            fixStaleBody: 'Das Diagramm hat sich seit der Prüfung geändert.',
            fixApplied: 'Korrektur angewendet',
            saveFailedTitle:
                'Lint-Einstellungen wurden nicht auf dem Server gespeichert',
            saveFailedBody:
                'Die vorherigen Einstellungen sind wieder aktiv. Versuchen Sie es erneut.',
        },
        lintText: {
            messages: {
                noPrimaryKey: 'Tabelle {{table}} hat keinen Primärschlüssel.',
                orphanTable: 'Tabelle {{table}} hat keine Beziehungen.',
                noDescription: 'Tabelle {{table}} hat keine Beschreibung.',
                reservedTable:
                    'Der Tabellenname „{{table}}“ ist ein reserviertes Wort.',
                reservedColumn:
                    'Die Spalte „{{table}}.{{column}}“ ist ein reserviertes Wort.',
                varcharNoLength:
                    'Spalte {{table}}.{{column}} ist {{type}} ohne Länge.',
                nullableInUniqueIndex:
                    'Spalte {{table}}.{{column}} ist nullable, aber Teil des eindeutigen Index {{index}}.',
                nullableUnique:
                    'Spalte {{table}}.{{column}} ist nullable, aber eindeutig.',
                indexRepeatsPk:
                    'Index {{index}} auf {{table}} wiederholt den Primärschlüssel.',
                indexDuplicate:
                    'Index {{index}} auf {{table}} dupliziert {{other}}.',
                indexCovered:
                    'Index {{index}} auf {{table}} wird bereits von {{other}} abgedeckt.',
                indexCoveredByPk:
                    'Index {{index}} auf {{table}} wird bereits vom Primärschlüssel abgedeckt.',
                fkTypeMismatch:
                    '{{from}}.{{column}} ist {{type}}, verweist aber auf {{to}}.{{toColumn}} mit dem Typ {{toType}}.',
                fkNoIndex:
                    'Fremdschlüssel {{from}}({{columns}}) → {{to}} hat keinen Index.',
                tableCase: 'Die Tabelle „{{name}}“ ist nicht {{style}}.',
                columnCase:
                    'Die Spalte „{{table}}.{{name}}“ ist nicht {{style}}.',
                tableSingular:
                    'Die Tabelle „{{table}}“ steht im Singular, die meisten Tabellen aber im Plural.',
                tablePlural:
                    'Die Tabelle „{{table}}“ steht im Plural, die meisten Tabellen aber im Singular.',
            },
            rules: {
                'table-without-primary-key': {
                    title: 'Tabelle ohne Primärschlüssel',
                    description:
                        'Jede Tabelle sollte einen Primärschlüssel haben.',
                },
                'foreign-key-without-index': {
                    title: 'Fremdschlüssel ohne Index',
                    description:
                        'Joins und Löschvorgänge in der übergeordneten Tabelle sind ohne Index auf der Fremdschlüsselspalte langsam.',
                },
                'foreign-key-type-mismatch': {
                    title: 'Fremdschlüsseltyp weicht von der referenzierten Spalte ab',
                    description:
                        'Die beiden Spalten einer Beziehung sollten denselben Typ haben.',
                },
                'nullable-in-unique-key': {
                    title: 'Nullable-Spalte in einem eindeutigen Schlüssel',
                    description:
                        'Die meisten Datenbanken erlauben in einem eindeutigen Schlüssel viele NULL-Werte, er erzwingt also nicht, was er zu erzwingen scheint.',
                },
                'duplicate-index': {
                    title: 'Doppelter Index',
                    description:
                        'Zwei Indizes auf denselben Spalten oder ein Index, der den Primärschlüssel wiederholt.',
                },
                'overlapping-index': {
                    title: 'Überlappender Index',
                    description:
                        'Ein Index, der nur der Anfang eines anderen Index ist, verursacht Schreibkosten ohne Nutzen.',
                },
                'naming-case': {
                    title: 'Uneinheitlicher Namensstil',
                    description: 'Mischung aus snake_case und camelCase.',
                },
                'naming-plural': {
                    title: 'Uneinheitliche Zahl bei Tabellennamen',
                    description:
                        'Mischung aus Singular- und Plural-Tabellennamen.',
                },
                'reserved-word': {
                    title: 'Reserviertes Wort als Name',
                    description:
                        'Namen, die reservierte SQL-Wörter sind, müssen überall in Anführungszeichen stehen.',
                },
                'orphan-table': {
                    title: 'Tabelle ohne Beziehungen',
                    description:
                        'Eine Tabelle, auf die nichts verweist und die auf nichts verweist.',
                },
                'missing-table-description': {
                    title: 'Tabelle ohne Beschreibung',
                    description:
                        'Dokumentieren Sie, wofür jede Tabelle gedacht ist.',
                },
                'varchar-without-length': {
                    title: 'varchar ohne Länge',
                    description:
                        'In SQL Server ist ein einfaches varchar ein Zeichen lang; MySQL und MariaDB lehnen es ab.',
                },
            },
        },
        lintSettings: {
            title: 'Lint-Einstellungen',
            description:
                'Wählen Sie, welche Regeln für dieses Diagramm laufen und wie schwerwiegend jede ist.',
            rules: 'Regeln',
            enabledCount: '{{enabled}} von {{total}} aktiv',
            enableRule: '{{title}} aktivieren',
            severityFor: 'Schweregrad für {{title}}',
            severity: {
                error: 'Fehler',
                warning: 'Warnung',
                info: 'Info',
            },
            naming: 'Benennung',
            nameStyle: 'Namensstil',
            styleAuto: 'Aus dem Diagramm erkennen',
            tableNames: 'Tabellennamen',
            tablesConsistent: 'Einheitlich',
            tablesPlural: 'Plural',
            tablesSingular: 'Singular',
            tablesAny: 'Nicht prüfen',
            reset: 'Auf Standard zurücksetzen',
            cancel: 'Abbrechen',
            save: 'Speichern',
        },
    },
    workspace: {
        lockedReason: {
            takenSelf:
                'Dieses Diagramm ist in einem anderen Tab oder Fenster zum Bearbeiten geöffnet und daher hier schreibgeschützt.',
            takenOther:
                '{{holder}} bearbeitet dieses Diagramm, daher ist es für Sie vorerst schreibgeschützt.',
            someoneElse: 'Jemand anderes',
            unbound:
                'Dieses Diagramm gehört zu keinem Projekt und ist daher schreibgeschützt. Verschieben Sie es in ein Projekt, um es zu bearbeiten.',
            lost: 'Sie haben auf dem Server keinen Zugriff mehr auf dieses Diagramm, daher ist es schreibgeschützt.',
            viewerProject:
                'Sie haben nur Leserechte für {{project}}. Bitten Sie einen Admin um die Rolle Bearbeiter, um Änderungen vorzunehmen.',
            viewerThis:
                'Sie haben nur Leserechte für dieses Projekt. Bitten Sie einen Admin um die Rolle Bearbeiter, um Änderungen vorzunehmen.',
            error: 'Der Server ist nicht erreichbar, daher ist dieses Diagramm vorerst schreibgeschützt.',
        },
        publishStatus: {
            notSynced: 'Nicht mit Server synchronisiert',
            notPublished: 'Nicht veröffentlicht',
            published: 'Veröffentlicht v{{version}}',
            publishedChanges:
                'Veröffentlicht v{{version}}, unveröffentlichte Änderungen',
        },
        shareLinks: {
            access: {
                anyone: 'Jeder mit dem Link',
                signed_in: 'Nur angemeldete Benutzer',
                off: 'Ausgeschaltet',
            },
            status: {
                active: 'Aktiv',
                off: 'Aus',
                expired: 'Abgelaufen',
                revoked: 'Widerrufen',
            },
            expiry: {
                revoked: 'Widerrufen {{when}}',
                never: 'Läuft nie ab',
                expired: 'Abgelaufen {{when}}',
                expires: 'Läuft ab {{when}}',
            },
        },
        viewer: {
            unnamedTable: 'unbenannt',
        },
        lastSaved: 'Gespeichert {{when}}',
        diagramSummary: {
            table_one: '{{count}} Tabelle',
            table_other: '{{count}} Tabellen',
            relationship_one: '{{count}} Beziehung',
            relationship_other: '{{count}} Beziehungen',
        },
        accessBanner: {
            moveAria: 'Projekt, in das dieses Diagramm verschoben wird',
            choosePlaceholder: 'Projekt wählen…',
            move: 'In Projekt verschieben',
            askAdmin:
                'Bitten Sie einen Admin, Sie zu einem Projekt hinzuzufügen.',
            retry: 'Erneut versuchen',
            takenHint:
                'Die Person muss das Diagramm verlassen, bevor Sie weiterarbeiten können.',
            takenSelfHint:
                'Schließen Sie den anderen Tab oder das andere Fenster, um hier weiterzuarbeiten.',
            poke: 'Anstupsen',
            poking: 'Stupse an…',
            pokeWaiting: 'Warte auf Antwort…',
            pokeLoading: 'Lädt…',
            pokeAgainIn: 'Erneut anstupsen in {{time}}',
            pokeHint: '{{holder}} bitten, dieses Diagramm zu verlassen',
            pokeSent:
                'Anfrage gesendet. Warte auf die Antwort von {{holder}}… ({{seconds}} s)',
            pokeDeclined:
                'Ihre Anfrage wurde abgelehnt; bitte versuchen Sie es erneut.',
            pokeUnanswered:
                '{{holder}} hat nicht geantwortet. Bitte versuchen Sie es erneut.',
            pokeAccepted:
                '{{holder}} hat das Diagramm verlassen. Die neueste Version wird geladen…',
        },
        poke: {
            request: {
                title: '{{requester}} möchte dieses Diagramm bearbeiten',
                description:
                    'Sie wurden gebeten, das Diagramm zu verlassen. Wenn Sie zustimmen, werden Ihre letzten Änderungen zuerst gespeichert, und das Diagramm ist danach für Sie schreibgeschützt. Wenn Sie ablehnen, wird die Person informiert, und Sie können weiterarbeiten.',
                decline: 'Ablehnen',
                agree: 'Zustimmen und verlassen',
                saving: 'Speichern…',
                failedTitle: 'Die Anfrage konnte nicht beantwortet werden',
                saveFailedTitle:
                    'Ihre Änderungen konnten nicht gespeichert werden',
                saveFailed:
                    'Sie bearbeiten dieses Diagramm weiterhin. Versuchen Sie es erneut oder lehnen Sie die Anfrage ab.',
            },
        },
        diagramAccess: {
            backToProjects: 'Zurück zu den Projekten',
            projectNotFound: 'Projekt nicht gefunden',
            projectNotFoundDetail:
                'Es existiert nicht oder Sie wurden nicht hinzugefügt.',
            diagramNotFound: 'Diagramm nicht gefunden',
            diagramNotFoundDetail:
                'Es ist nicht in diesem Projekt oder Sie haben keinen Zugriff darauf.',
            openFailed: 'Dieses Diagramm konnte nicht geöffnet werden',
            retry: 'Erneut versuchen',
            unpublished:
                'Dieses Diagramm wurde noch nicht veröffentlicht. Bitten Sie einen Bearbeiter, es zu veröffentlichen.',
        },
        newDiagram: {
            defaultName: 'Unbenanntes Diagramm',
            title: 'Neues Diagramm',
            description:
                'Es wird in {{project}} erstellt und alle dort Zugewiesenen können es öffnen.',
            nameLabel: 'Diagrammname',
            databaseType: 'Datenbanktyp',
            creating: 'Wird erstellt…',
            create: 'Diagramm erstellen',
            import: 'Aus Datenbank importieren…',
        },
        projectDiagrams: {
            empty: 'Noch keine Diagramme in diesem Projekt.',
            table: 'Diagramme',
            name: 'Name',
            createdBy: 'Erstellt von',
            created: 'Erstellt',
            lastModified: 'Zuletzt geändert',
            tables: 'Tabellen',
            role: {
                owner: 'Admin',
                editor: 'Bearbeiter',
                viewer: 'Betrachter',
            },
            savedHere: 'In diesem Browser gespeichert',
            counts: '{{tables}}, {{relationships}}',
            actionsFor: 'Aktionen für {{title}}',
            open: 'Öffnen',
            getLatestFromServer: 'Neueste vom Server abrufen',
            deleteForEveryone: 'Für alle löschen',
            deleteTitle: 'Dieses Diagramm löschen?',
            discardTitle: 'Ihre lokale Kopie verwerfen?',
            deleteDescription:
                '„{{title}}“ wird für alle im Projekt gelöscht. Dies kann nicht rückgängig gemacht werden.',
            discardDescription:
                'Änderungen an „{{title}}“, die nicht im Projekt gespeichert wurden, gehen verloren, und die neueste Version wird heruntergeladen.',
            cancel: 'Abbrechen',
            getLatest: 'Neueste abrufen',
        },
        projectOpen: {
            descriptionEdit:
                'Öffnen Sie ein Diagramm aus diesem Projekt oder erstellen Sie ein neues.',
            descriptionView: 'Öffnen Sie ein Diagramm aus diesem Projekt.',
            searchPlaceholder: 'Diagramme suchen…',
            searchLabel: 'Diagramme suchen',
            noMatch: 'Kein Diagramm entspricht „{{query}}“.',
            cancel: 'Abbrechen',
            newDiagram: 'Neues Diagramm',
            openDiagram: 'Diagramm öffnen',
        },
        publish: {
            published: 'Veröffentlicht v{{version}}',
            failed: 'Veröffentlichung fehlgeschlagen',
            settingFailed: 'Die Einstellung konnte nicht geändert werden',
            buttonAria: 'Veröffentlichen. {{status}}',
            button: 'Veröffentlichen',
            title: 'Diagramm veröffentlichen',
            description:
                '{{status}}. Betrachter sehen nur veröffentlichte Versionen.',
            note: 'Notiz (optional)',
            autoPublish: 'Bei jedem Speichern automatisch veröffentlichen',
        },
        listError: {
            retry: 'Erneut versuchen',
        },
        autosave: {
            conflict: 'Jemand anderes hat eine neuere Version gespeichert',
            overwriteTitle: 'Gespeicherte Version überschreiben?',
            overwriteBody:
                'Ihre Version ersetzt die neuere Version, die jemand anderes gespeichert hat. Deren Änderungen gehen verloren.',
            overwriteCancel: 'Abbrechen',
            overwrite: 'Mit meiner überschreiben',
            notSaved: 'Nicht gespeichert',
            otherTab:
                'Dieses Diagramm wurde in einem anderen Tab geändert. Laden Sie die Seite neu, um die Änderungen zu sehen; Speichern hier ersetzt sie.',
            volatile:
                'Dieser Browser blockiert den Speicher, daher werden Änderungen nicht gespeichert. Exportieren Sie Ihr Diagramm, bevor Sie gehen.',
            storageFailed:
                'Die Browser-Datenbank konnte nicht eingerichtet werden, daher können deine gespeicherten Diagramme noch nicht angezeigt werden. Es wurde nichts gelöscht.',
            storageRetry: 'Erneut versuchen',
            loadFailed:
                'Dieses Diagramm konnte nicht geladen werden. Es ist weiterhin gespeichert; das Problem kann vorübergehend sein.',
            loadRetry: 'Erneut versuchen',
            notSavedRetry: 'Nicht gespeichert. Zum erneuten Versuch klicken',
            unsaved: 'Ungespeicherte Änderungen',
            unsavedRetry: 'Ungespeicherte Änderungen. Zum Speichern klicken',
            saving: 'Wird gespeichert…',
            saved: 'Im Projekt gespeichert',
        },
        share: {
            accessAnyone: 'Jeder mit dem Link',
            accessSignedIn: 'Angemeldete Benutzer',
            accessOff: 'Aus',
            copyFailed:
                'Kopieren fehlgeschlagen. Markieren Sie den Link und kopieren Sie ihn manuell.',
            title: 'Teilen',
            description:
                'Schreibgeschützte Links zeigen die neueste veröffentlichte Version. Veröffentlichen Sie, um zu aktualisieren, was Betrachter sehen.',
            urlLabel: 'Freigabe-URL',
            copied: 'Kopiert',
            copy: 'Link kopieren',
            urlHidden:
                'Die URL dieses Links kann nicht erneut angezeigt werden. Erzeugen Sie ihn neu, um einen neuen zu erhalten.',
            access: 'Zugriff',
            accessAria: 'Wer diesen Link öffnen kann',
            expires: 'Läuft ab',
            live: 'Live-Aktualisierungen',
            confirmRegenerate: 'Ja, neu erzeugen',
            keepLink: 'Behalten',
            regenerateWarning:
                'Die aktuelle URL funktioniert für niemanden mehr, der sie hat.',
            regenerate: 'Neu erzeugen',
            create: 'Link erstellen',
        },
        shareList: {
            loading: 'Wird geladen…',
            empty: 'Dieses Diagramm hat keine Freigabelinks.',
            label: 'Freigabelinks',
            live: 'Live',
            made: 'Erstellt',
            madeBy: 'Erstellt von',
            madeByDeleted: 'Erstellt von einem gelöschten Benutzer',
            confirmRevoke: 'Ja, widerrufen',
            keep: 'Behalten',
            revoke: 'Widerrufen',
            revokeWarning:
                'Jeder, der diesen Link verwendet, verliert sofort den Zugriff, auch Personen, die ihn live ansehen. Dies kann nicht rückgängig gemacht werden.',
        },
        viewerPage: {
            brand: 'QBase',
            pageTitle: 'QBase - Geteiltes Diagramm',
            titleNamed: 'QBase - {{name}}',
            loading: 'Wird geladen…',
            notPublishedTitle: 'Noch nicht veröffentlicht',
            notPublishedDetail:
                'Der Link funktioniert, aber der Eigentümer hat dieses Diagramm noch nicht veröffentlicht. Versuchen Sie es später erneut.',
            notFoundTitle: 'Link nicht verfügbar',
            notFoundDetail:
                'Dieser Link existiert nicht, ist abgelaufen oder wurde widerrufen.',
            loginTitle: 'Zum Ansehen anmelden',
            loginDetail:
                'Der Eigentümer hat dieses Diagramm auf angemeldete Benutzer beschränkt.',
            signIn: 'Anmelden',
            error: 'Dieses Diagramm konnte nicht geladen werden.',
            retry: 'Erneut versuchen',
            status: 'v{{version}} · schreibgeschützt',
            statusLive: 'v{{version}} · live · schreibgeschützt',
            search: 'Tabellen und Felder suchen',
        },
        viewerNode: {
            view: 'Sicht',
            fieldCount_one: '{{count}} Feld',
            fieldCount_other: '{{count}} Felder',
            unique: 'Eindeutig',
            uniqueShort: 'UQ',
            notNull: 'Nicht null',
            noFields: 'Keine Felder',
        },
    },
};
